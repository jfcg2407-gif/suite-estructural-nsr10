"""
Cimentación profunda — capacidad del PILOTE y reparto de cargas en el CABEZAL.

Tercer hermano de `zapatas.py` y `muro_contencion.py`. Cuando el suelo
superficial no da, la carga se lleva abajo con pilotes y arriba se reparte con
un cabezal (dado). Dos problemas encadenados:

    1. cuánto resiste UN pilote        → fricción lateral + punta
    2. cómo se reparte la carga        → cabezal rígido, P/n ± M·x/Σx²

CALIBRACIÓN
    Contra dos hojas de cálculo profesionales de terceros. El banco NO está en
    este repositorio (vive en un proyecto privado); los valores quedaron INLINE
    en tests/test_cabezal_pilotes.py. Lo que se pudo y lo que NO se pudo
    verificar, anotado:

    · CHH BARCELONA — VERIFICADO a 5e-07 en cuatro comprobaciones:
        Qs = π·D·Σ(fs·ΔL)  con  fs = c   (método α con α = 1)
      Ojo: α = 1 es OPTIMISTA. La práctica usual reduce α entre 0.5 y 1.0 según
      la consistencia de la arcilla. Si este módulo se corre con α<1 NO va a
      coincidir con esa hoja, y no será un error del código.

    · PILOTES HINCADOS — verificado solo PARCIALMENTE:
        estrato 2:  fs = αu·su = 0.30·80.598831 = 24.179649  ✓ exacto
        estrato 1:  αu·su = 13.154425 pero la hoja pone 8.164615  ✗
      No se pudo reproducir el estrato 1 con β·σ'v, K·σ'v·tan(δ) ni su desde
      c-φ. Puede ser un tope de fs, un cambio de método, o un error de la hoja.
      NO se usa como referencia.

UNIDADES (las de obra): longitudes en m, cargas en Tn, cohesión y presiones en
Tn/m², peso específico en Tn/m³.

Módulo PURO.
"""
from __future__ import annotations

import math

from engine import flexion

GAMMA_CONCRETO = 2.4          # Tn/m³
from engine.flexion import PHI_CORTE, RHO_TEMP  # fuente única  # noqa: F401

FS_FRICCION = 2.0             # factores usuales; se dejan parametrizados
FS_PUNTA = 3.0

# Separación mínima entre ejes de pilotes, en diámetros. Menos que esto y los
# bulbos de presión se solapan tanto que el grupo trabaja como un bloque.
SEP_MIN_DIAMETROS = 2.5


# ══════════════════════════════════════════════════════════════════════════════
# CAPACIDAD DE UN PILOTE
# ══════════════════════════════════════════════════════════════════════════════

def friccion_alfa(estratos: list[dict], D: float, alfa: float = 1.0) -> dict:
    """Fricción lateral en suelo cohesivo por el método α.

        fs = α · su          en cada estrato
        Qs = π · D · Σ(fs · ΔL)

    Args:
        estratos: lista de {"su": Tn/m², "espesor": m} de arriba hacia abajo.
                  Se admite "c" como alias de "su" (las hojas usan las dos).
        D:        diámetro del pilote [m]
        alfa:     factor de adherencia. 1.0 reproduce la hoja CHH BARCELONA;
                  0.5–1.0 es lo usual según consistencia.
    """
    if D <= 0:
        raise ValueError("D debe ser > 0")
    if not estratos:
        raise ValueError("hace falta al menos un estrato")

    perimetro = math.pi * D
    suma_fs_dl = 0.0
    detalle = []
    for e in estratos:
        su = e.get("su", e.get("c"))
        if su is None:
            raise ValueError(f"estrato sin su/c: {e}")
        dl = e["espesor"]
        if dl < 0:
            raise ValueError("espesor negativo")
        fs = alfa * su
        suma_fs_dl += fs * dl
        detalle.append({"su": su, "espesor": dl, "fs": fs,
                        "aporte": perimetro * fs * dl})

    return {"perimetro": perimetro, "suma_fs_dl": suma_fs_dl,
            "Qs": perimetro * suma_fs_dl, "alfa": alfa, "detalle": detalle}


def punta_cohesivo(su_punta: float, D: float, Nc: float = 9.0) -> dict:
    """Capacidad por punta en arcilla: Qp = Nc · su · Ap, con Nc = 9."""
    if D <= 0:
        raise ValueError("D debe ser > 0")
    Ap = math.pi * D * D / 4.0
    return {"Ap": Ap, "Nc": Nc, "Qp": Nc * su_punta * Ap}


def capacidad_pilote(estratos: list[dict], D: float, su_punta: float,
                     alfa: float = 1.0, fs_friccion: float = FS_FRICCION,
                     fs_punta: float = FS_PUNTA) -> dict:
    """Capacidad admisible de un pilote: fricción y punta con SUS factores.

    Se afectan por separado a propósito. La fricción se moviliza con muy poco
    asentamiento y la punta necesita mucho más; usar un único FS global mezcla
    dos cosas que no se comportan igual.
    """
    fr = friccion_alfa(estratos, D, alfa)
    pu = punta_cohesivo(su_punta, D)
    Q_adm = fr["Qs"] / fs_friccion + pu["Qp"] / fs_punta
    return {"friccion": fr, "punta": pu,
            "Qu": fr["Qs"] + pu["Qp"], "Q_adm": Q_adm,
            "fs_friccion": fs_friccion, "fs_punta": fs_punta}


# ══════════════════════════════════════════════════════════════════════════════
# GRUPO
# ══════════════════════════════════════════════════════════════════════════════

def eficiencia_grupo(m: int, n: int, s: float, D: float) -> dict:
    """Eficiencia del grupo por Converse-Labarre.

        η = 1 − θ/90 · [ (n−1)m + (m−1)n ] / (m·n)     con θ = arctan(D/s)

    Pilotes juntos se estorban: sus bulbos de presión se solapan y el grupo
    resiste menos que la suma de sus partes. Con s/D grande, η → 1.
    """
    if m < 1 or n < 1:
        raise ValueError("m y n deben ser >= 1")
    if s <= 0 or D <= 0:
        raise ValueError("s y D deben ser > 0")

    razon = s / D
    theta = math.degrees(math.atan(D / s))
    if m == 1 and n == 1:
        eta = 1.0
    else:
        eta = 1.0 - theta / 90.0 * (((n - 1) * m + (m - 1) * n) / (m * n))

    return {"m": m, "n": n, "n_pilotes": m * n, "s_sobre_D": razon,
            "theta_grados": theta, "eficiencia": eta,
            "separacion_suficiente": razon >= SEP_MIN_DIAMETROS}


# ══════════════════════════════════════════════════════════════════════════════
# CABEZAL
# ══════════════════════════════════════════════════════════════════════════════

def reparto_cargas(P: float, Mx: float, My: float,
                   posiciones: list[tuple[float, float]]) -> dict:
    """Carga en cada pilote suponiendo cabezal RÍGIDO.

        Qi = P/n + Mx·yi/Σy² + My·xi/Σx²

    Las posiciones van respecto del centroide del grupo. Si alguna carga sale
    negativa el pilote está traccionado: no es necesariamente un error, pero
    hay que diseñarlo para eso y se marca.
    """
    n = len(posiciones)
    if n == 0:
        raise ValueError("hace falta al menos un pilote")

    sum_x2 = sum(x * x for x, _ in posiciones)
    sum_y2 = sum(y * y for _, y in posiciones)

    cargas = []
    for x, y in posiciones:
        q = P / n
        if sum_y2 > 0:
            q += Mx * y / sum_y2
        if sum_x2 > 0:
            q += My * x / sum_x2
        cargas.append(q)

    traccionados = [i for i, q in enumerate(cargas) if q < 0]
    return {"cargas": cargas, "n": n, "Q_max": max(cargas), "Q_min": min(cargas),
            "sum_x2": sum_x2, "sum_y2": sum_y2,
            "traccionados": traccionados, "hay_traccion": bool(traccionados)}


def malla_rectangular(m: int, n: int, s: float) -> list[tuple[float, float]]:
    """Posiciones de una malla m×n de paso s, centrada en el origen."""
    if m < 1 or n < 1:
        raise ValueError("m y n deben ser >= 1")
    x0 = (m - 1) * s / 2.0
    y0 = (n - 1) * s / 2.0
    return [(i * s - x0, j * s - y0) for i in range(m) for j in range(n)]


def punzonamiento_cabezal(Q_max: float, D: float, h_cabezal: float,
                          fc: float, recubrimiento: float = 0.075) -> dict:
    """Punzonamiento de UN pilote contra el cabezal.

        bo = π(D + d)        perímetro crítico a d/2 de la cara del pilote
        φVc = φ·1.06·√f'c·bo·d

    Es el chequeo que decide el espesor del cabezal. Si no cumple, engrosar —
    no sirve poner más acero.
    """
    d = h_cabezal - recubrimiento
    if d <= 0:
        raise ValueError("el recubrimiento se come todo el canto")
    d_cm = d * 100.0
    bo_cm = math.pi * (D + d) * 100.0
    Vc = flexion.vc_punzonamiento(bo_cm, d_cm, fc)        # Tn
    phiVc = PHI_CORTE * Vc
    return {"d": d, "bo": bo_cm / 100.0, "Vc": Vc, "phiVc": phiVc,
            "Vu": Q_max, "cumple": Q_max <= phiVc,
            "aprovechamiento": Q_max / phiVc if phiVc else float("inf")}


def punzonamiento_columna(P: float, c_columna: float, h_cabezal: float,
                          fc: float, posiciones: list, cargas: list,
                          recubrimiento: float = 0.075) -> dict:
    """Punzonamiento de la COLUMNA contra el cabezal — C.11.11.

        bo = 4(c + d)        perímetro crítico a d/2 de la cara de la columna
        Vu = P − Σ(reacciones de los pilotes DENTRO del perímetro)

    Este chequeo faltaba. `verificar_cabezal` verificaba el punzonamiento del
    PILOTE contra el cabezal y decía «chequeo completo», pero el modo en que la
    columna atraviesa el cabezal —el mismo de una zapata— no se miraba. En un
    cabezal de pocos pilotes bien separados suele ser el que GOBIERNA el
    espesor, porque casi toda la carga queda fuera del perímetro crítico.

    Un pilote cuenta como «dentro» si su CENTRO cae dentro del perímetro: es la
    simplificación usual, y va del lado seguro cuando el pilote queda a caballo
    (se descuenta su reacción entera y el Vu resultante es menor... por eso el
    resultado se compara además contra el caso sin descuento en las pruebas).
    """
    d = h_cabezal - recubrimiento
    if d <= 0 or c_columna <= 0:
        return {"aplica": False}
    lado = c_columna + d                       # lado del perímetro crítico (m)
    dentro = sum(q for (x, y), q in zip(posiciones, cargas)
                 if abs(x) <= lado / 2.0 and abs(y) <= lado / 2.0)
    Vu = max(P - dentro, 0.0)
    bo_cm = 4.0 * lado * 100.0
    Vc = flexion.vc_punzonamiento(bo_cm, d * 100.0, fc,
                                  c_columna * 100.0, c_columna * 100.0)
    phiVc = PHI_CORTE * Vc
    return {"aplica": True, "d": d, "bo": bo_cm / 100.0, "lado_critico": lado,
            "Q_dentro": round(dentro, 3), "Vu": round(Vu, 3),
            "Vc": Vc, "phiVc": phiVc, "cumple": Vu <= phiVc,
            "aprovechamiento": Vu / phiVc if phiVc else float("inf")}


def verificar_cabezal(P: float, Mx: float, My: float, m: int, n: int,
                      s: float, D: float, h_cabezal: float, fc: float,
                      Q_adm_pilote: float, c_columna: float = 0.0,
                      fy: float = 4200.0) -> dict:
    """Chequeo completo del grupo y del cabezal.

    Devuelve el reparto, la eficiencia del grupo, los DOS punzonamientos —el
    del pilote más cargado contra el cabezal y el de la columna contra el
    cabezal— y el veredicto de cada cosa por separado, para poder ver QUÉ falla
    y no solo que algo falla.
    """
    pos = malla_rectangular(m, n, s)
    rep = reparto_cargas(P, Mx, My, pos)
    ef = eficiencia_grupo(m, n, s, D)
    pun = punzonamiento_cabezal(rep["Q_max"], D, h_cabezal, fc)
    pun_col = punzonamiento_columna(P, c_columna, h_cabezal, fc,
                                    pos, rep["cargas"])

    Q_adm_efectiva = Q_adm_pilote * ef["eficiencia"]
    capacidad_ok = rep["Q_max"] <= Q_adm_efectiva

    geom = borde_minimo(m, n, s, D)
    resultado = {
        "posiciones": pos, "reparto": rep, "grupo": ef, "punzonamiento": pun,
        "punzonamiento_columna": pun_col,
        "geometria": geom,
        "Q_adm_pilote": Q_adm_pilote, "Q_adm_efectiva": Q_adm_efectiva,
        "capacidad": {"Q_max": rep["Q_max"], "Q_adm_efectiva": Q_adm_efectiva,
                      "cumple": capacidad_ok},
    }

    # Flexión y cortante solo si se dio el lado de la columna: sin eso no hay
    # sección crítica que definir.
    if c_columna and c_columna > 0:
        d = pun["d"]
        mx = momento_cara_columna(pos, rep["cargas"], c_columna, eje="x")
        my = momento_cara_columna(pos, rep["cargas"], c_columna, eje="y")
        resultado["flexion_x"] = acero_cabezal(mx["Mu"], geom["By"], h_cabezal,
                                                fc, fy)
        resultado["flexion_y"] = acero_cabezal(my["Mu"], geom["Bx"], h_cabezal,
                                                fc, fy)
        resultado["momento_x"], resultado["momento_y"] = mx, my
        resultado["cortante_x"] = cortante_una_direccion(
            pos, rep["cargas"], c_columna, d, geom["By"], fc, eje="x")
        resultado["cortante_y"] = cortante_una_direccion(
            pos, rep["cargas"], c_columna, d, geom["Bx"], fc, eje="y")
        cortante_ok = (resultado["cortante_x"]["cumple"]
                       and resultado["cortante_y"]["cumple"])
        secciones_ok = (resultado["flexion_x"]["cuantia"]["seccion_suficiente"]
                        and resultado["flexion_y"]["cuantia"]["seccion_suficiente"])
    else:
        cortante_ok = secciones_ok = True

    resultado["cumple_todo"] = (capacidad_ok and pun["cumple"]
                                and pun_col.get("cumple", True)
                                and ef["separacion_suficiente"]
                                and not rep["hay_traccion"]
                                and cortante_ok and secciones_ok)
    return resultado


# ══════════════════════════════════════════════════════════════════════════════
# FLEXIÓN, CORTANTE Y GEOMETRÍA DEL CABEZAL
# ══════════════════════════════════════════════════════════════════════════════

# Distancia mínima del BORDE del pilote al borde del cabezal. Es lo que hace
# falta para anclar el acero y para absorber el desvío de hincado, que en obra
# nunca es cero.
BORDE_LIBRE_MIN = 0.15          # m
RECUBRIMIENTO = 0.075           # m, contra suelo


def momento_cara_columna(posiciones: list[tuple[float, float]],
                         cargas: list[float], c_columna: float,
                         eje: str = "x") -> dict:
    """Momento en la cara de la columna, por las reacciones de los pilotes.

    La sección crítica del cabezal es la cara de la columna (C.15.4.2). Solo
    aportan los pilotes que quedan MÁS ALLÁ de esa cara: los de adentro
    descargan directo por la biela y no flectan el cabezal.

        Mu = Σ Qi · (|xi| − c/2)      para los pilotes con |xi| > c/2

    Args:
        c_columna: lado de la columna en la dirección analizada [m]
        eje:       'x' o 'y'
    """
    if len(posiciones) != len(cargas):
        raise ValueError("posiciones y cargas no coinciden")
    if eje not in ("x", "y"):
        raise ValueError("eje debe ser 'x' o 'y'")

    idx = 0 if eje == "x" else 1
    cara = c_columna / 2.0

    M = 0.0
    aportan = []
    for (pos, q) in zip(posiciones, cargas):
        brazo = abs(pos[idx]) - cara
        if brazo > 0 and q > 0:
            M += q * brazo
            aportan.append({"pos": pos, "Q": q, "brazo": brazo})

    return {"Mu": M, "cara": cara, "eje": eje, "pilotes_que_aportan": aportan,
            "n_aportan": len(aportan)}


def cortante_una_direccion(posiciones: list[tuple[float, float]],
                           cargas: list[float], c_columna: float,
                           d: float, B_cabezal: float, fc: float,
                           eje: str = "x") -> dict:
    """Cortante en una dirección, en la sección a 'd' de la cara de la columna.

    Aportan los pilotes cuyo centro queda más allá de esa sección. Un pilote
    justo sobre la sección crítica se cuenta completo: es la hipótesis
    conservadora y evita discutir repartos parciales.
    """
    if d <= 0:
        raise ValueError("d debe ser > 0")
    idx = 0 if eje == "x" else 1
    seccion = c_columna / 2.0 + d

    Vu = sum(q for pos, q in zip(posiciones, cargas)
             if abs(pos[idx]) >= seccion and q > 0)
    phiVc = PHI_CORTE * flexion.vc_unidireccional(B_cabezal * 100.0,
                                                  d * 100.0, fc)

    return {"Vu": Vu, "phiVc": phiVc, "seccion_critica": seccion,
            "cumple": Vu <= phiVc,
            "aprovechamiento": (Vu / phiVc) if phiVc else float("inf")}


def acero_cabezal(Mu: float, B_cabezal: float, h_cabezal: float,
                  fc: float, fy: float,
                  recubrimiento: float = RECUBRIMIENTO) -> dict:
    """Acero de flexión del cabezal en una dirección, con mínimo por retracción.

    El As sale para el ancho COMPLETO del cabezal, no por metro: el cabezal es
    una pieza, no una franja continua como la zapata corrida de un muro.
    """
    d = h_cabezal - recubrimiento
    if d <= 0:
        raise ValueError("el recubrimiento se come todo el canto")

    b_cm, d_cm = B_cabezal * 100.0, d * 100.0
    As = flexion.as_flexion(Mu, b_cm, d_cm, fc, fy)
    As_min = RHO_TEMP * b_cm * h_cabezal * 100.0
    As_req = max(As, As_min)
    cuantia = flexion.chequeo_cuantia(As_req, b_cm, d_cm, fc, fy)

    return {"d": d, "As_flexion_cm2": As, "As_min_cm2": As_min,
            "As_req_cm2": As_req, "manda_minimo": As_min > As,
            "cuantia": cuantia}


def borde_minimo(m: int, n: int, s: float, D: float,
                 borde_libre: float = BORDE_LIBRE_MIN) -> dict:
    """Dimensiones mínimas del cabezal para que los pilotes quepan con borde.

        B = (m−1)·s + D + 2·borde_libre

    El borde libre se mide desde el BORDE del pilote, no desde su eje: es lo
    que hace falta para anclar el acero y para absorber el desvío de hincado,
    que en obra nunca es cero.
    """
    if borde_libre < 0:
        raise ValueError("el borde libre no puede ser negativo")
    Bx = (m - 1) * s + D + 2.0 * borde_libre
    By = (n - 1) * s + D + 2.0 * borde_libre
    return {"Bx": Bx, "By": By, "borde_libre": borde_libre,
            "area": Bx * By}


# ══════════════════════════════════════════════════════════════════════════════
# SUELO GRANULAR — MÉTODO β Y PUNTA
# ══════════════════════════════════════════════════════════════════════════════

# Topes de la práctica (API RP2A). Sin ellos, un pilote muy largo en arena da
# capacidades que el suelo no entrega: la fricción y la punta se saturan por
# rotura de granos y por arqueo, no crecen indefinidamente con la profundidad.
FS_LIMITE = 10.0        # Tn/m² — tope de fricción unitaria
QP_LIMITE = 1100.0      # Tn/m² — tope de resistencia unitaria de punta
GAMMA_AGUA = 1.0        # Tn/m³


def esfuerzo_efectivo(estratos: list[dict], profundidad_nf: float | None = None
                      ) -> list[dict]:
    """σ'v en el punto MEDIO de cada estrato, descontando el agua.

    Es el paso que más se equivoca a mano: abajo del nivel freático el suelo
    pesa γ − γw, no γ. Con 10 m de arena saturada la diferencia es del orden
    del 40 % en σ'v, y eso va directo a la fricción y a la punta.

    Args:
        estratos:       [{"espesor": m, "gamma": Tn/m³, ...}] de arriba abajo
        profundidad_nf: profundidad del nivel freático [m]. None = sin agua.
    """
    nf = float("inf") if profundidad_nf is None else profundidad_nf
    if nf < 0:
        raise ValueError("el nivel freático no puede estar sobre el terreno")

    salida = []
    z_techo = 0.0
    sigma_techo = 0.0

    for e in estratos:
        dl = e["espesor"]
        if dl <= 0:
            raise ValueError("espesor debe ser > 0")
        gamma = e.get("gamma")
        if gamma is None:
            raise ValueError(f"estrato sin gamma: {e}")

        z_base = z_techo + dl
        # Tramo seco y tramo sumergido dentro de ESTE estrato
        seco = max(0.0, min(z_base, nf) - z_techo)
        sumergido = max(0.0, z_base - max(z_techo, nf))
        gamma_ef = gamma - GAMMA_AGUA

        sigma_base = sigma_techo + gamma * seco + gamma_ef * sumergido
        sigma_medio = (sigma_techo + sigma_base) / 2.0

        salida.append({**e, "z_techo": z_techo, "z_base": z_base,
                       "z_medio": (z_techo + z_base) / 2.0,
                       "sigma_v_techo": sigma_techo,
                       "sigma_v_base": sigma_base,
                       "sigma_v_medio": sigma_medio,
                       "sumergido_m": sumergido})
        z_techo, sigma_techo = z_base, sigma_base

    return salida


def beta_desde_phi(phi_grados: float, k0_factor: float = 1.0) -> float:
    """β = K·tan(δ), con K = K₀ = 1 − sen φ y δ = φ.

    Es la estimación de Burland para pilote sin desplazamiento (preexcavado).
    Para pilote hincado el hincado densifica y K sube: eso se pasa con
    `k0_factor` (1.5–2.0 es lo usual), no se esconde adentro.
    """
    if not 0 < phi_grados < 90:
        raise ValueError(f"φ fuera de rango: {phi_grados}")
    phi = math.radians(phi_grados)
    k0 = 1.0 - math.sin(phi)
    return k0_factor * k0 * math.tan(phi)


def friccion_beta(estratos: list[dict], D: float,
                  profundidad_nf: float | None = None,
                  k0_factor: float = 1.0,
                  limitar: bool = True) -> dict:
    """Fricción lateral en suelo granular por el método β.

        fs = β · σ'v        con tope FS_LIMITE si `limitar`
        Qs = π · D · Σ(fs · ΔL)

    Args:
        estratos: [{"espesor", "gamma", "phi"}] de arriba hacia abajo
        limitar:  aplica el tope de la práctica. Desactivarlo sirve para
                  comparar contra hojas que no lo usan.
    """
    if D <= 0:
        raise ValueError("D debe ser > 0")
    if not estratos:
        raise ValueError("hace falta al menos un estrato")

    capas = esfuerzo_efectivo(estratos, profundidad_nf)
    perimetro = math.pi * D
    suma = 0.0
    detalle = []

    for c in capas:
        phi = c.get("phi")
        if phi is None:
            raise ValueError(f"estrato granular sin phi: {c}")
        beta = beta_desde_phi(phi, k0_factor)
        fs_bruto = beta * c["sigma_v_medio"]
        fs = min(fs_bruto, FS_LIMITE) if limitar else fs_bruto
        suma += fs * c["espesor"]
        detalle.append({"phi": phi, "espesor": c["espesor"], "beta": beta,
                        "sigma_v_medio": c["sigma_v_medio"],
                        "fs_bruto": fs_bruto, "fs": fs,
                        "topado": limitar and fs_bruto > FS_LIMITE,
                        "aporte": perimetro * fs * c["espesor"]})

    return {"perimetro": perimetro, "suma_fs_dl": suma,
            "Qs": perimetro * suma, "k0_factor": k0_factor,
            "capas": capas, "detalle": detalle,
            "alguna_topada": any(d["topado"] for d in detalle)}


def nq_meyerhof(phi_grados: float) -> float:
    """Nq = e^(π·tanφ) · tan²(45 + φ/2). Forma clásica de Prandtl-Reissner,
    la que usan Meyerhof y Vesic para capacidad portante."""
    if not 0 < phi_grados < 90:
        raise ValueError(f"φ fuera de rango: {phi_grados}")
    phi = math.radians(phi_grados)
    return math.exp(math.pi * math.tan(phi)) * math.tan(math.radians(45.0) + phi / 2.0) ** 2


def punta_granular(sigma_v_punta: float, phi_grados: float, D: float,
                   limitar: bool = True) -> dict:
    """Capacidad por punta en arena: Qp = σ'v · Nq · Ap, con tope.

    El tope importa: sin él, un pilote de 30 m en arena densa da una punta que
    ningún ensayo de carga ha medido nunca.
    """
    if D <= 0:
        raise ValueError("D debe ser > 0")
    Ap = math.pi * D * D / 4.0
    nq = nq_meyerhof(phi_grados)
    qp_bruto = sigma_v_punta * nq
    qp = min(qp_bruto, QP_LIMITE) if limitar else qp_bruto
    return {"Ap": Ap, "Nq": nq, "qp_bruto": qp_bruto, "qp": qp,
            "topado": limitar and qp_bruto > QP_LIMITE, "Qp": qp * Ap}


def capacidad_pilote_mixto(estratos: list[dict], D: float,
                           profundidad_nf: float | None = None,
                           alfa: float = 1.0, k0_factor: float = 1.0,
                           fs_friccion: float = FS_FRICCION,
                           fs_punta: float = FS_PUNTA,
                           limitar: bool = True) -> dict:
    """Capacidad de un pilote que atraviesa estratos cohesivos Y granulares.

    Cada estrato declara su `tipo`:
        "cohesivo"  → método α, necesita `su` (o `c`)
        "granular"  → método β, necesita `phi` y `gamma`

    La punta se calcula con el tipo del ÚLTIMO estrato, que es donde apoya.
    Estratigrafías reales casi nunca son de un solo tipo; forzar todo a α o
    todo a β es de donde salen las capacidades que no se parecen al ensayo.
    """
    if not estratos:
        raise ValueError("hace falta al menos un estrato")

    capas = esfuerzo_efectivo(
        [{**e, "gamma": e.get("gamma", 1.8)} for e in estratos],
        profundidad_nf)
    perimetro = math.pi * D
    suma = 0.0
    detalle = []

    for c in capas:
        tipo = c.get("tipo", "cohesivo")
        if tipo == "cohesivo":
            su = c.get("su", c.get("c"))
            if su is None:
                raise ValueError(f"estrato cohesivo sin su/c: {c}")
            fs = alfa * su
            metodo = f"α={alfa}"
        elif tipo == "granular":
            phi = c.get("phi")
            if phi is None:
                raise ValueError(f"estrato granular sin phi: {c}")
            beta = beta_desde_phi(phi, k0_factor)
            fs_bruto = beta * c["sigma_v_medio"]
            fs = min(fs_bruto, FS_LIMITE) if limitar else fs_bruto
            metodo = f"β={beta:.3f}"
        else:
            raise ValueError(f"tipo desconocido: {tipo}")

        suma += fs * c["espesor"]
        detalle.append({"tipo": tipo, "metodo": metodo, "fs": fs,
                        "espesor": c["espesor"],
                        "aporte": perimetro * fs * c["espesor"]})

    Qs = perimetro * suma
    ultima = capas[-1]
    if ultima.get("tipo", "cohesivo") == "granular":
        pu = punta_granular(ultima["sigma_v_base"], ultima["phi"], D, limitar)
    else:
        pu = punta_cohesivo(ultima.get("su", ultima.get("c", 0.0)), D)

    return {"friccion": {"Qs": Qs, "suma_fs_dl": suma, "detalle": detalle},
            "punta": pu, "capas": capas,
            "Qu": Qs + pu["Qp"],
            "Q_adm": Qs / fs_friccion + pu["Qp"] / fs_punta,
            "tipo_punta": ultima.get("tipo", "cohesivo")}


# ══════════════════════════════════════════════════════════════════════════════
# TRACCIÓN — ARRANCAMIENTO
# ══════════════════════════════════════════════════════════════════════════════

# La fricción en tracción es MENOR que en compresión. Al traccionar, el pilote
# se estira y su diámetro se reduce por Poisson, y en el caso granular baja el
# esfuerzo normal sobre el fuste. 0.75 es el valor corriente; algunos códigos
# usan 2/3, que es más conservador.
FACTOR_TRACCION = 0.75
FS_TRACCION = 2.0


def traccion_pilote(Qs_compresion: float, D: float, longitud: float,
                    gamma_concreto: float = GAMMA_CONCRETO,
                    factor: float = FACTOR_TRACCION,
                    fs: float = FS_TRACCION) -> dict:
    """Capacidad admisible al arrancamiento de UN pilote.

        Qt = factor · Qs  +  W_pilote

    Dos diferencias con la compresión que hay que tener presentes:

    · la PUNTA no aporta nada — al levantar, abajo no hay nada que empuje;
    · el peso propio del pilote SÍ aporta, y es lo único que no depende del
      suelo. En pilotes cortos y gruesos llega a ser la mitad de la capacidad.

    Args:
        Qs_compresion: fricción lateral última en compresión [Tn]
        longitud:      longitud enterrada del pilote [m]
        factor:        reducción de fricción en tracción
    """
    if D <= 0 or longitud <= 0:
        raise ValueError("D y longitud deben ser > 0")

    volumen = math.pi * D * D / 4.0 * longitud
    W = volumen * gamma_concreto
    Qs_t = factor * Qs_compresion
    Qu = Qs_t + W

    return {"Qs_traccion": Qs_t, "W_pilote": W, "volumen": volumen,
            "Qu_traccion": Qu, "Q_adm_traccion": Qu / fs,
            "factor": factor, "fs": fs,
            "fraccion_peso_propio": (W / Qu) if Qu else 0.0}


def bloque_traccion_grupo(m: int, n: int, s: float, D: float,
                          longitud: float, estratos: list[dict],
                          h_cabezal: float,
                          profundidad_nf: float | None = None,
                          alfa: float = 1.0,
                          gamma_concreto: float = GAMMA_CONCRETO,
                          fs: float = FS_TRACCION) -> dict:
    """Arrancamiento del GRUPO como bloque.

    Un grupo traccionado puede fallar de dos maneras y hay que mirar las dos:
    que se salgan los pilotes uno por uno, o que salga TODO el bloque de suelo
    encerrado entre ellos. Con pilotes juntos manda el bloque, y es el modo que
    se olvida.

    El bloque es un prisma de lados Bx × By que corta el suelo por sus caras:

        Qu_bloque = perímetro · Σ(su · ΔL)  +  W_bloque  +  W_cabezal

    donde W_bloque es el peso del suelo encerrado, que también hay que levantar.
    """
    geom = borde_minimo(m, n, s, D)
    Bx, By = geom["Bx"], geom["By"]
    perimetro = 2.0 * (Bx + By)

    capas = esfuerzo_efectivo(
        [{**e, "gamma": e.get("gamma", 1.8)} for e in estratos],
        profundidad_nf)

    suma_su_dl = 0.0
    peso_suelo = 0.0
    for c in capas:
        su = c.get("su", c.get("c"))
        if su is None:
            raise ValueError(f"estrato sin su/c para el bloque: {c}")
        suma_su_dl += alfa * su * c["espesor"]
        peso_suelo += c["gamma"] * c["espesor"]

    W_bloque = Bx * By * peso_suelo
    W_cabezal = Bx * By * h_cabezal * gamma_concreto
    Qu = perimetro * suma_su_dl + W_bloque + W_cabezal

    return {"Bx": Bx, "By": By, "perimetro": perimetro,
            "suma_su_dl": suma_su_dl, "friccion_bloque": perimetro * suma_su_dl,
            "W_bloque_suelo": W_bloque, "W_cabezal": W_cabezal,
            "Qu_bloque": Qu, "Q_adm_bloque": Qu / fs}


def verificar_traccion(reparto: dict, Qs_compresion: float, D: float,
                       longitud: float, m: int, n: int, s: float,
                       estratos: list[dict], h_cabezal: float,
                       profundidad_nf: float | None = None,
                       alfa: float = 1.0) -> dict:
    """Chequea los pilotes traccionados por los DOS modos de falla.

    Manda el menor de los dos, que es lo que la práctica pide y lo que la
    intuición suele saltarse: con pilotes juntos, el bloque puede ser bastante
    menos que la suma de los pilotes sueltos.
    """
    if not reparto["hay_traccion"]:
        return {"aplica": False, "cumple": True,
                "motivo": "ningún pilote traccionado"}

    T_max = abs(reparto["Q_min"])
    n_tracc = len(reparto["traccionados"])
    T_total = sum(abs(q) for q in reparto["cargas"] if q < 0)

    indiv = traccion_pilote(Qs_compresion, D, longitud)
    bloque = bloque_traccion_grupo(m, n, s, D, longitud, estratos, h_cabezal,
                                    profundidad_nf, alfa)

    cumple_indiv = T_max <= indiv["Q_adm_traccion"]
    cumple_bloque = T_total <= bloque["Q_adm_bloque"]

    return {"aplica": True, "T_max_pilote": T_max, "T_total": T_total,
            "n_traccionados": n_tracc,
            "individual": indiv, "bloque": bloque,
            "cumple_individual": cumple_indiv, "cumple_bloque": cumple_bloque,
            "modo_critico": ("bloque" if not cumple_bloque else
                             "individual" if not cumple_indiv else "ninguno"),
            "cumple": cumple_indiv and cumple_bloque}
