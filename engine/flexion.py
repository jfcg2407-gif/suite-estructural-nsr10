"""
engine/flexion.py — cálculo ÚNICO de acero a flexión y cortante en secciones
rectangulares de concreto reforzado.

Mismo motivo que `secciones.py`: `_as_flexion` estaba copiado en `zapatas.py` y
en `muro_contencion.py`, y `cabezal_pilotes.py` iba a ser la tercera copia. Tres
implementaciones del mismo bloque de compresión es exactamente la situación que
la auditoría de 2026-07-11 encontró con el parser de secciones — cada copia
diverge sola y la divergencia no se ve hasta que un resultado sale mal.

Acá está LA fórmula; los módulos conservan sus wrappers finos porque cada uno
tiene su propia firma y sus propias unidades (zapatas trabaja con b variable,
muro y cabezal por franja de 1 m). `tests/test_flexion.py` exige que todos
coincidan: si alguien toca una copia, la batería lo caza.

UNIDADES: Mu en Tn·m, dimensiones en cm, f'c y fy en kg/cm², As en cm².

Módulo PURO.
"""
from __future__ import annotations

import math

PHI_FLEX = 0.9
PHI_CORTE = 0.75
ITERACIONES = 12     # ahora convergen a la vez el bloque 'a' y el φ

ES_ACERO = 2.04e6    # módulo del acero (kg/cm²) — C.8.5.2
ECU = 0.003          # deformación última del concreto — C.10.2.3
EPS_T_MIN = 0.004    # C.10.3.5: εt mínimo en elementos a flexión
EPS_T_TC = 0.005     # C.9.3.2: por encima, controlada por tracción → φ = 0.90
RHO_TEMP = 0.0018    # retracción y temperatura (C.7.12) — losas y zapatas
RHO_MAX_VIGA = 0.025 # vigas de pórtico, cada cara: C.21.5.2.1 (DES) y C.21.3.4.3 (DMO)


def phi_flexion(eps_t: float, fy: float) -> float:
    """φ de flexión por deformación del acero extremo — NSR-10 C.9.3.2.

    0.65 (controlada por compresión, εt ≤ εy) → 0.90 (controlada por tracción,
    εt ≥ 0.005), con transición LINEAL en medio.
    """
    ey = fy / ES_ACERO
    if eps_t >= EPS_T_TC:
        return 0.90
    if eps_t <= ey:
        return 0.65
    return 0.65 + (eps_t - ey) * 0.25 / (EPS_T_TC - ey)


def as_flexion(Mu_Tnm: float, b_cm: float, d_cm: float, fc: float, fy: float,
               phi: float | None = None, iteraciones: int = ITERACIONES,
               detalle: bool = False):
    """As [cm²] por flexión, iterando el bloque de compresión.

        As = Mu·10⁵ / (φ·fy·(d − a/2))      con  a = As·fy/(0.85·f'c·b)

    Se arranca con a = d/5 y se itera: cada vuelta usa el 'a' de la anterior.
    Es el método de las hojas de cálculo de obra.

    ⚠ φ ya NO es 0.90 fijo. Con `phi=None` (lo normal) se calcula
    εt = 0.003·(d−c)/c con c = a/β₁ y se aplica la transición de C.9.3.2,
    convergiendo φ y el bloque a la vez. Pasar un número lo fuerza, que sirve
    para reproducir una hoja que trabajó con φ constante.

    El φ fijo subestimaba el acero en toda sección que no estuviera controlada
    por tracción, y este motor lo comparten zapatas, muro de contención y
    cabezal de pilotes — los tres a la vez. Las cinco secciones calibradas
    contra hojas reales no se mueven: todas dan εt entre 0.016 y 0.069, muy por
    encima del 0.005, así que su φ ya era 0.90.

    φ nunca baja del valor en εt = 0.004: por debajo la sección NO está
    permitida (C.10.3.5) y seguir bajando φ solo realimenta el bucle —más acero
    → menos εt → menos φ— y escupe un As que la sección no puede desarrollar.

    Devuelve 0.0 si el momento o el canto útil no son positivos — un voladizo
    sin momento no necesita acero por flexión, lo cubre el mínimo.
    `detalle=True` devuelve {As_cm2, phi, eps_t, rho, avisos, permitida}.
    """
    Mu = abs(Mu_Tnm)
    if Mu <= 0 or d_cm <= 0 or b_cm <= 0:
        return ({"As_cm2": 0.0, "phi": PHI_FLEX, "eps_t": None, "rho": 0.0,
                 "avisos": [], "permitida": True} if detalle else 0.0)

    b1 = beta1(fc)
    fijo = phi is not None
    phi_piso = phi_flexion(EPS_T_MIN, fy)
    ph = float(phi) if fijo else PHI_FLEX
    a, As, eps_t = d_cm / 5.0, 0.0, EPS_T_TC
    for _ in range(iteraciones):
        previo = As
        As = Mu * 1e5 / (ph * fy * (d_cm - a / 2.0))
        a = As * fy / (0.85 * fc * b_cm)
        c = a / b1
        eps_t = ECU * (d_cm - c) / c if c > 1e-9 else EPS_T_TC
        if not fijo:
            ph = max(phi_flexion(eps_t, fy), phi_piso)
        # Se sale cuando converge el ACERO, no cuando converge φ. Cortar por φ
        # deja el bloque 'a' en su valor de arranque (d/5) en cuanto φ se queda
        # quieto —que es SIEMPRE en sección controlada por tracción, porque
        # arranca y termina en 0.90— y el As sale un 3.5-7.5 % alto.
        if abs(As - previo) < 1e-6:
            break

    if not detalle:
        return As

    avisos = []
    if eps_t < EPS_T_MIN:
        avisos.append(
            f"εt = {eps_t:.4f} < 0.004: la sección NO está permitida por "
            f"C.10.3.5 — subir el peralte, ensanchar o ir a doble armadura.")
    elif eps_t < EPS_T_TC:
        avisos.append(
            f"εt = {eps_t:.4f}: sección en TRANSICIÓN → φ = {ph:.3f} (no 0.90). "
            f"El acero ya sale con ese φ.")
    return {"As_cm2": As, "phi": round(ph, 3), "eps_t": round(eps_t, 5),
            "rho": round(As / (b_cm * d_cm), 5), "avisos": avisos,
            "permitida": eps_t >= EPS_T_MIN}


# El Título C escribe las expresiones de cortante SOLO en MPa. Los coeficientes
# en unidades de obra se DERIVAN con el factor exacto √10.1972; escribirlos ya
# redondeados —0.53 por 0.5429, 1.06 por 1.0538— hace que la misma regla dé
# hasta 2.4 % distinto según por qué módulo se entre.
KGCM2_POR_MPA = 10.19716213
_K = math.sqrt(KGCM2_POR_MPA)
K_VC_UNI = _K * 0.17      # C.11.2.1.1 — Vc de una dirección (≈0.5429)
K_VC_PUN = _K * 0.33      # C.11.11.2.1(c) — tercera expresión (≈1.0538)
K_VS_MAX = _K * 0.66      # C.11.4.7.9 — tope de Vs (≈2.1076)
ALFA_S = {"interior": 40, "borde": 30, "esquina": 20}   # C.11.11.2.1


def vc_unidireccional(b_cm: float, d_cm: float, fc: float) -> float:
    """Vc [Tn] en cortante de una dirección — C.11.2.1.1: 0.17·√f'c (MPa)."""
    return K_VC_UNI * math.sqrt(fc) * b_cm * d_cm / 1000.0


def vc_punzonamiento(bo_cm: float, d_cm: float, fc: float,
                     t1_cm: float | None = None, t2_cm: float | None = None,
                     alfa_s: int = 40) -> float:
    """Vc [Tn] de punzonamiento — C.11.11.2.1: el MENOR de las TRES.

        vc = mín[ 0.17(1 + 2/βc) ,  0.083(αs·d/bo + 2) ,  0.33 ] · √f'c   [MPa]

    ⚠ Acá solo estaba la TERCERA, que es la MAYOR de las tres. Faltaban la de
    βc —relación de lados de la columna— y la de αs·d/bo. En una columna
    alargada eso sobrestima φVc y una zapata que NO cumple se reporta «ok»:

        0.30×0.60 → sin diferencia      0.25×1.00 → **+29 %**
        0.20×1.20 → **+46 %**

    `t1_cm`/`t2_cm` son los lados de la columna. Sin ellos se asume βc = 1
    (cuadrada), donde el primer término da 0.51 y no gobierna nunca — o sea que
    el resultado es el de antes y ningún llamador viejo cambia de golpe.
    `alfa_s`: 40 interior, 30 borde, 20 esquina (ver `ALFA_S`).
    """
    raiz = math.sqrt(fc)
    beta_c = (max(t1_cm, t2_cm) / max(min(t1_cm, t2_cm), 1e-9)
              if t1_cm and t2_cm else 1.0)
    vc = min(_K * 0.17 * (1.0 + 2.0 / beta_c),
             _K * 0.083 * (alfa_s * d_cm / max(bo_cm, 1e-9) + 2.0),
             K_VC_PUN) * raiz
    return vc * bo_cm * d_cm / 1000.0


def beta1(fc: float) -> float:
    """β₁ del bloque equivalente de Whitney (C.10.2.7.3): 0.85 hasta 280
    kg/cm² y baja 0.05 por cada 70 kg/cm² de más, con piso en 0.65."""
    if fc <= 280:
        return 0.85
    return max(0.65, 0.85 - 0.05 * (fc - 280) / 70.0)


def rho_balanceada(fc: float, fy: float) -> float:
    """ρb = 0.85·β₁·(f'c/fy)·(6000/(6000+fy)) — falla simultánea del acero y
    del concreto."""
    return 0.85 * beta1(fc) * fc / fy * (6000.0 / (6000.0 + fy))


def rho_max(fc: float, fy: float, factor: float = 0.75) -> float:
    """ρmáx = 0.75·ρb (C.10.3.3). Pasado ese punto el concreto se aplasta antes
    de que fluya el acero: la falla es frágil y sin aviso. Si el As necesario lo
    supera, el problema es el espesor de la sección, no el refuerzo."""
    return factor * rho_balanceada(fc, fy)


def rho_eps_t(eps_t: float, fc: float, fy: float) -> float:
    """Cuantía que produce exactamente esa deformación del acero extremo.

    De c/d = εcu/(εcu + εt) y ρ = 0.85·f'c·β₁·(c/d)/fy.
    """
    c_d = ECU / (ECU + eps_t)
    return 0.85 * fc / fy * beta1(fc) * c_d


def chequeo_cuantia(As_cm2: float, b_cm: float, d_cm: float,
                    fc: float, fy: float, As_comp_cm2: float = 0.0,
                    d_comp_cm: float = 0.0) -> dict:
    """¿La sección alcanza? — NSR-10 C.10.3.5: εt ≥ 0.004.

    Antes esto comparaba contra ρmáx = 0.75·ρb, que es el criterio del
    ACI 318-99. Desde el 318-02 —y la NSR-10 lo sigue— el límite de ductilidad
    se escribe en DEFORMACIÓN, no en cuantía, y los dos no coinciden: 0.75·ρb
    cae en εt = 0.00380, así que aprobaba secciones con εt entre 0.0038 y 0.004
    que la norma rechaza (≈3 % de holgura en ρ).

    Con acero también en la cara comprimida (`As_comp_cm2`, a `d_comp_cm` del borde)
    entra más a tracción (C.10.3.5.1): lo que ese acero toma con εt = 0.004, menos el
    concreto que reemplaza. Lo cuentan `As_max_cm2` y `seccion_suficiente`.

    Se conserva `rho_max` en la salida porque es la referencia con la que mucha
    gente todavía lee un diseño, pero el veredicto lo da C.10.3.5.
    """
    area = b_cm * d_cm
    rho = As_cm2 / area if area > 0 else float("inf")
    rmax = rho_max(fc, fy)
    r_norma = rho_eps_t(EPS_T_MIN, fc, fy)
    c = d_cm * ECU / (ECU + EPS_T_MIN)                  # eje neutro con εt = 0.004
    fs_comp = 0.0
    if As_comp_cm2 > 0 and c > 0:
        fs_comp = max(-fy, min(fy, ES_ACERO * ECU * (c - d_comp_cm) / c))
        if beta1(fc) * c > d_comp_cm:
            fs_comp -= 0.85 * fc
    As_max = r_norma * area + As_comp_cm2 * fs_comp / fy
    return {"rho": rho, "rho_max": rmax, "rho_c1035": r_norma,
            "seccion_suficiente": area > 0 and rho <= As_max / area,
            "As_max_cm2": As_max}
