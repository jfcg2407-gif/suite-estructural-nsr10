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
ITERACIONES = 4      # con 4 vueltas el bloque 'a' ya convergió a <0.01 cm²


def as_flexion(Mu_Tnm: float, b_cm: float, d_cm: float, fc: float, fy: float,
               phi: float = PHI_FLEX, iteraciones: int = ITERACIONES) -> float:
    """As [cm²] por flexión, iterando el bloque de compresión.

        As = Mu·10⁵ / (φ·fy·(d − a/2))      con  a = As·fy/(0.85·f'c·b)

    Se arranca con a = d/5 y se itera: cada vuelta usa el 'a' de la anterior.
    Es el método de las hojas de cálculo de obra y converge en 3–4 vueltas.

    Devuelve 0.0 si el momento o el canto útil no son positivos — un voladizo
    sin momento no necesita acero por flexión, lo cubre el mínimo.
    """
    Mu = abs(Mu_Tnm)
    if Mu <= 0 or d_cm <= 0 or b_cm <= 0:
        return 0.0
    a = d_cm / 5.0
    As = 0.0
    for _ in range(iteraciones):
        As = Mu * 1e5 / (phi * fy * (d_cm - a / 2.0))
        a = As * fy / (0.85 * fc * b_cm)
    return As


def vc_unidireccional(b_cm: float, d_cm: float, fc: float) -> float:
    """Vc [Tn] en cortante de una dirección = 0.53·√f'c·b·d (C.11)."""
    return 0.53 * math.sqrt(fc) * b_cm * d_cm / 1000.0


def vc_punzonamiento(bo_cm: float, d_cm: float, fc: float) -> float:
    """Vc [Tn] en cortante de dos direcciones = 1.06·√f'c·bo·d (C.11.11)."""
    return 1.06 * math.sqrt(fc) * bo_cm * d_cm / 1000.0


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


def chequeo_cuantia(As_cm2: float, b_cm: float, d_cm: float,
                    fc: float, fy: float) -> dict:
    """Compara la cuantía necesaria contra ρmáx y dice si la sección alcanza."""
    area = b_cm * d_cm
    rho = As_cm2 / area if area > 0 else float("inf")
    rmax = rho_max(fc, fy)
    return {"rho": rho, "rho_max": rmax, "seccion_suficiente": rho <= rmax,
            "As_max_cm2": rmax * area}
