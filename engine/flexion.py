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
from numbers import Real

PHI_FLEX = 0.9
PHI_CORTE = 0.75

ES_ACERO = 2.04e6    # módulo del acero (kg/cm²) — C.8.5.2
ECU = 0.003          # deformación última del concreto — C.10.2.3
EPS_T_MIN = 0.004    # C.10.3.5: εt mínimo en elementos a flexión
EPS_T_TC = 0.005     # C.9.3.2: por encima, controlada por tracción → φ = 0.90
RHO_MAX_VIGA = 0.025 # vigas de pórtico, cada cara: C.21.5.2.1 (DES) y C.21.3.4.3 (DMO)
KGCM2_POR_MPA = 10.19716213


def revisar_materiales(fc: float | None = None, fy: float | None = None,
                       unidad: str = "kg/cm²") -> None:
    """ValueError si f'c baja de 17 MPa (C.5.1.1) o fy pasa de 550 MPa (C.9.4). Los dos
    tienen además un tope del otro lado, para que no pase un dato en la unidad cruzada:
    las cimentaciones van en kg/cm², y `cortante_viga` y `despiece`, en MPa."""
    en_mpa = 1.0 if unidad == "MPa" else 1.0 / KGCM2_POR_MPA
    if fc is not None and not 16.6 <= fc * en_mpa <= 140.0:            # 170 kg/cm² pasa
        raise ValueError(f"f'c = {fc:g} {unidad}: la norma pide 17 MPa o más (C.5.1.1). "
                         f"Acá va en {unidad}.")
    if fy is not None and not 200.0 <= fy * en_mpa <= 551.0:
        raise ValueError(f"fy = {fy:g} {unidad}: la norma deja hasta 550 MPa (C.9.4). "
                         f"Acá va en {unidad}.")


def revisar_numeros(libres: dict | None = None, **no_negativos) -> None:
    """ValueError si un dato no es un número: falta, es NaN (como llega un hueco de una tabla),
    infinito o texto. Y si uno de los `no_negativos` viene con signo menos: un desplante de
    −1.50 m, como cota, le sumaba capacidad al suelo. `libres` = los que pueden llevar signo."""
    for nombre, v in {**(libres or {}), **no_negativos}.items():
        if not isinstance(v, Real) or not math.isfinite(v):
            raise ValueError(f"{nombre} = {v!r}: hace falta un número.")
        if v < 0 and nombre in no_negativos:
            raise ValueError(f"{nombre} = {v:g}: va sin signo, no puede ser negativo.")


def cuantia_retraccion(fy: float) -> float:
    """Cuantía mínima de losas y zapatas, sobre el área bruta — C.7.12.2.1 (Decreto 340 de
    2012) y C.10.5.4. `fy` en kg/cm².

        grado 280 y 350   0.0020
        grado 420         0.0018
        más               0.0018·420/fy, sin bajar de 0.0014
    """
    revisar_materiales(fy=fy)
    fy_mpa = fy / KGCM2_POR_MPA
    if fy_mpa <= 351.0:
        return 0.0020
    return max(0.0014, 0.0018 * min(1.0, 420.0 / fy_mpa))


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


def as_minimo(b_cm: float, d_cm: float, fc: float, fy: float) -> float:
    """As mínimo [cm²] a flexión — C.10.5.1: (0.25·√f'c ≥ 1.4 MPa)/fy · b·d."""
    revisar_materiales(fc, fy)
    return max(0.25 * _K * math.sqrt(fc), 1.4 * KGCM2_POR_MPA) / fy * b_cm * d_cm


def _acero_con_phi(Mu: float, b: float, d: float, fc: float, fy: float,
                   phi: float) -> float:
    """As con φ fijo: la raíz menor de Mu = φ·As·fy·(d − a/2). Infinito si no hay raíz."""
    u = 2.0 * Mu * 1e5 / (phi * 0.85 * fc * b * d * d)
    if u > 1.0:
        return math.inf
    return Mu * 1e5 / (phi * fy * d * (1.0 + math.sqrt(1.0 - u)) / 2.0)


def _acero_en_transicion(Mu: float, b: float, d: float, fc: float,
                         fy: float) -> float | None:
    """As con 0.004 ≤ εt < 0.005, donde φ cambia con la deformación (C.9.3.2).

    Con x = c/d queda φ = A + B/x, y (A·x + B)·(1 − β₁·x/2) = m vuelve a ser de segundo
    grado. None si no hay raíz en ese tramo: con fy alto φ baja más rápido de lo que
    sube Mn, y más acero ya no da más momento.
    """
    ey, medio_b1 = fy / ES_ACERO, beta1(fc) / 2.0          # ey < 0.003: fy ≤ 550 MPa
    k = 0.25 / (EPS_T_TC - ey)
    A, B = 0.65 - (ECU + ey) * k, ECU * k
    m = Mu * 1e5 / (0.85 * fc * beta1(fc) * b * d * d)
    p, q = A * medio_b1, A - B * medio_b1
    raiz = q * q - 4.0 * p * (m - B)
    if p <= 0 or raiz < 0:
        return None
    x = (q - math.sqrt(raiz)) / (2.0 * p)
    x_tc, x_max = (ECU / (ECU + eps) for eps in (EPS_T_TC, EPS_T_MIN))
    if not x_tc - 1e-9 <= x <= x_max + 1e-9:
        return None
    return 0.85 * fc * beta1(fc) * x * b * d / fy


def as_flexion(Mu_Tnm: float, b_cm: float, d_cm: float, fc: float, fy: float,
               phi: float | None = None, detalle: bool = False):
    """As [cm²] por flexión simple: el menor acero que da φ·Mn = Mu.

        Mu = φ·As·fy·(d − a/2)      con  a = As·fy/(0.85·f'c·b)

    Es una ecuación de segundo grado y se resuelve cerrada, sin vueltas.

    ⚠ φ no es 0.90 fijo. Con `phi=None` (lo normal), si la sección no llega a εt = 0.005
    entra la transición de C.9.3.2. Pasar un número lo fuerza, que sirve para reproducir
    una hoja que trabajó con φ constante.

    ⚠ Si el momento no cabe en la sección devuelve INFINITO: ningún acero a tracción
    alcanza. Quien toma el mayor con el mínimo lo conserva, y `chequeo_cuantia` lo
    rechaza. Entre ese caso y εt = 0.004 devuelve el acero con el φ de 0.004, que pasa
    del máximo de C.10.3.5 y tampoco está permitido.

    Devuelve 0.0 si el momento o el canto útil no son positivos — un voladizo
    sin momento no necesita acero por flexión, lo cubre el mínimo.
    `detalle=True` devuelve {As_cm2, phi, eps_t, rho, avisos, permitida}.
    """
    revisar_materiales(fc, fy)
    Mu = abs(Mu_Tnm)
    if Mu <= 0 or d_cm <= 0 or b_cm <= 0:
        return ({"As_cm2": 0.0, "phi": PHI_FLEX, "eps_t": None, "rho": 0.0,
                 "avisos": [], "permitida": True} if detalle else 0.0)

    def deformacion(As: float) -> float:
        c = As * fy / (0.85 * fc * b_cm * beta1(fc))
        return ECU * (d_cm / c - 1.0)

    seccion = (Mu, b_cm, d_cm, fc, fy)
    ph = PHI_FLEX if phi is None else float(phi)
    As = _acero_con_phi(*seccion, ph)
    if phi is None and deformacion(As) < EPS_T_TC:
        phi_piso = phi_flexion(EPS_T_MIN, fy)
        As = _acero_en_transicion(*seccion) or _acero_con_phi(*seccion, phi_piso)
        ph = max(phi_flexion(deformacion(As), fy), phi_piso)
    if not detalle:
        return As

    eps_t = deformacion(As)
    permitida = eps_t >= EPS_T_MIN - 1e-9
    avisos = []
    if math.isinf(As):
        avisos.append(
            "ningún acero a tracción da ese momento: la sección NO alcanza "
            "(C.10.3.5) — subir el peralte, ensanchar o ir a doble armadura.")
    elif not permitida:
        avisos.append(
            f"εt = {eps_t:.4f} < 0.004: la sección NO está permitida por "
            f"C.10.3.5 — subir el peralte, ensanchar o ir a doble armadura.")
    elif eps_t < EPS_T_TC:
        avisos.append(
            f"εt = {eps_t:.4f}: sección en TRANSICIÓN → φ = {ph:.3f} (no 0.90). "
            f"El acero ya sale con ese φ.")
    return {"As_cm2": As, "phi": round(ph, 3), "eps_t": round(eps_t, 5),
            "rho": round(As / (b_cm * d_cm), 5), "avisos": avisos,
            "permitida": permitida}


# El Título C escribe las expresiones de cortante SOLO en MPa. Los coeficientes
# en unidades de obra se DERIVAN con el factor exacto √10.1972; escribirlos ya
# redondeados —0.53 por 0.5429, 1.06 por 1.0538— hace que la misma regla dé
# hasta 2.4 % distinto según por qué módulo se entre.
_K = math.sqrt(KGCM2_POR_MPA)
RAIZ_FC_MAX = 8.3 * _K    # C.11.1.2: √f'c ≤ 8.3 MPa en cortante (f'c de 69 MPa)
K_VC_UNI = _K * 0.17      # C.11.2.1.1 — Vc de una dirección (≈0.5429)
K_VC_PUN = _K * 0.33      # C.11.11.2.1(c) — tercera expresión (≈1.0538)
K_VS_MAX = _K * 0.66      # C.11.4.7.9 — tope de Vs (≈2.1076)
ALFA_S = {"interior": 40, "borde": 30, "esquina": 20}   # C.11.11.2.1


def raiz_fc(fc: float) -> float:
    """√f'c [kg/cm²] para cortante, con el tope de C.11.1.2."""
    revisar_materiales(fc)
    return min(math.sqrt(fc), RAIZ_FC_MAX)


def desarrollo_recto(db_cm: float, fc: float, fy: float, cb_cm: float) -> float:
    """ℓd [cm] de una barra recta a tracción, abajo y sin epóxico — C.12.2.3 con Ktr = 0:

        ℓd = fy·ψs / (1.1·√f'c·mín(cb/db; 2.5)) · db ≥ 30 cm

    `cb_cm`: lo menor entre el centro de la barra al borde de concreto y la mitad de la
    separación entre barras. ψs es 0.8 hasta la #6. No se descuenta el acero de más: C.12.2.5 no
    lo deja en edificios DES (C.21.1.1.6), y acá no se sabe de cuál es."""
    psi_s = 0.8 if db_cm < 2.0 else 1.0
    return max(30.0, fy / (_K * raiz_fc(fc)) * psi_s / (1.1 * min(cb_cm / db_cm, 2.5))
               * db_cm)


def desarrollo_a_compresion(db_cm: float, fc: float, fy: float) -> float:
    """ℓdc [cm] de una barra a compresión — C.12.3.2: el mayor de 0.24·fy/√f'c·db y
    0.043·fy·db, y al menos 20 cm. El gancho no cuenta (C.12.5.5)."""
    return max(20.0, 0.24 * fy / (_K * raiz_fc(fc)) * db_cm, 0.043 * fy / _K ** 2 * db_cm)


def desarrollo_con_gancho(db_cm: float, fc: float, fy: float, uso: float = 1.0) -> float:
    """ℓdh [cm] con gancho estándar — C.12.5.2 (Decreto 945 de 2017): 0.24·fy/√f'c·db, por
    0.7 (C.12.5.3(a): 6.5 cm o más al costado y 5 en la punta, lo que hay en una zapata) y
    por `uso`, el acero que hace falta sobre el que hay (C.12.5.3(d)). Al menos 8·db y 15 cm."""
    return max(15.0, 8.0 * db_cm, 0.7 * 0.24 * fy / (_K * raiz_fc(fc)) * db_cm * uso)


def vc_unidireccional(b_cm: float, d_cm: float, fc: float) -> float:
    """Vc [Tn] en cortante de una dirección — C.11.2.1.1: 0.17·√f'c (MPa)."""
    return K_VC_UNI * raiz_fc(fc) * b_cm * d_cm / 1000.0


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
    raiz = raiz_fc(fc)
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
