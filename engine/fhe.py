"""
Motor de cálculo FHE — NSR-10 Capítulo A.4.
"""
import math
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from engine.nsr10_data import (FA_AA, FA_TABLE, FV_AV, FV_TABLE, coef_periodo,
                               cu_periodo, fila_periodo, zona_amenaza)


@dataclass
class StoreyInput:
    nombre: str
    altura_acum: float   # altura acumulada desde la base (m)
    peso: float          # Wi (kN)
    Lx: Optional[float] = None   # medidas en planta (m), para la torsión accidental
    Ly: Optional[float] = None


@dataclass
class FHEResultado:
    # Parámetros de sitio
    Aa: float; Av: float
    Fa: float; Fv: float
    SMS: float; SM1: float
    T0: float; Ts: float; TL: float

    # Coeficiente sísmico. `T` es el período con el que se calculó: el que entró
    # (`T_dado`) o el tope `T_max` = Cu·Ta si se pasaba.
    T: float
    I: float; R: float
    Cs: float; Cs_min: float; Cs_max: float
    Cs_gov: float
    # Coeficiente ELÁSTICO = Sa(T)·I, SIN R. Estilo Jorge: el User Coefficient en
    # ETABS usa este valor; la reducción por R va en el factor de las combinaciones
    # (1/R). Así el caso es elástico → derivas directas.
    C_elastico: float

    # Peso y cortante base
    W: float
    V: float

    # Distribución por piso
    pisos: list     # un dict por piso, en el orden en que se dieron
    k: float

    # Tope del período (A.4.2.1). Ta, Cu y T_max son None si no se dio un sistema
    # que esté en la Tabla A.4.2-1; en `avisos` va lo que hay que mirar.
    T_dado: Optional[float] = None
    Ta: Optional[float] = None
    Cu: Optional[float] = None
    T_max: Optional[float] = None
    avisos: list = field(default_factory=list)


def _interpolar(tabla: dict, ref_vals: list, suelo: str, val: float) -> float:
    """Interpolación lineal en la tabla Fa o Fv."""
    row = tabla[suelo]
    if val <= ref_vals[0]:
        return row[0]
    if val >= ref_vals[-1]:
        return row[-1]
    for i in range(len(ref_vals) - 1):
        if ref_vals[i] <= val <= ref_vals[i + 1]:
            t = (val - ref_vals[i]) / (ref_vals[i + 1] - ref_vals[i])
            return row[i] + t * (row[i + 1] - row[i])
    return row[-1]


def interpolar_detalle(tabla: dict, ref_vals: list, suelo: str, val: float) -> dict:
    """
    Igual que _interpolar pero devuelve el DETALLE del cálculo para mostrarlo:
        {valor, exacto, x0, x1, y0, y1}
    exacto=True si el valor está tabulado directamente (sin interpolación).
    """
    row = tabla[suelo]
    if val <= ref_vals[0]:
        return {"valor": row[0], "exacto": True, "x0": ref_vals[0], "x1": None,
                "y0": row[0], "y1": None}
    if val >= ref_vals[-1]:
        return {"valor": row[-1], "exacto": True, "x0": ref_vals[-1], "x1": None,
                "y0": row[-1], "y1": None}
    for i, rv in enumerate(ref_vals):
        if abs(val - rv) < 1e-9:
            return {"valor": row[i], "exacto": True, "x0": rv, "x1": None,
                    "y0": row[i], "y1": None}
    for i in range(len(ref_vals) - 1):
        if ref_vals[i] < val < ref_vals[i + 1]:
            t = (val - ref_vals[i]) / (ref_vals[i + 1] - ref_vals[i])
            v = row[i] + t * (row[i + 1] - row[i])
            return {"valor": v, "exacto": False,
                    "x0": ref_vals[i], "x1": ref_vals[i + 1],
                    "y0": row[i], "y1": row[i + 1]}
    return {"valor": row[-1], "exacto": True, "x0": ref_vals[-1], "x1": None,
            "y0": row[-1], "y1": None}


def _exigir(ok: bool, mensaje: str) -> None:
    if not ok:
        raise ValueError(mensaje)


def _positivo(v) -> bool:
    return v is not None and math.isfinite(v) and v > 0


def _revisar_datos(Aa, Av, suelo, I, R, T, pisos, Fa_manual, Fv_manual) -> None:
    """Un dato imposible se rechaza diciendo cuál es. Antes salía una división
    por cero, o un cortante de cero que parecía un resultado."""
    _exigir(_positivo(Aa) and _positivo(Av),
            "Aa y Av tienen que ser mayores que cero (Tabla A.2.3-2 y Apéndice A-4).")
    _exigir(_positivo(I) and I >= 1.0, "I no baja de 1.00 (Tabla A.2.5-1).")
    _exigir(_positivo(R), "R tiene que ser mayor que cero (Tablas A.3-1 a A.3-4).")
    _exigir(_positivo(T), "T tiene que ser mayor que cero.")
    for nombre, valor in (("Fa", Fa_manual), ("Fv", Fv_manual)):
        _exigir(valor is None or _positivo(valor), f"{nombre} tiene que ser mayor que cero.")
    _exigir(suelo in FA_TABLE or suelo == "F",
            f"Perfil de suelo «{suelo}»: tiene que ser A, B, C, D, E o F (A.2.4).")
    _exigir(suelo != "F" or None not in (Fa_manual, Fv_manual),
            "El suelo tipo F no tiene Fa ni Fv en las Tablas A.2.4-3 y A.2.4-4: hacen "
            "falta los que defina el ingeniero geotecnista (A.2.10.1.1 y A.2.10.1.4), "
            "en `Fa_manual` y `Fv_manual`.")
    for p in pisos:
        _exigir(math.isfinite(p.peso) and p.peso >= 0, f"El peso de {p.nombre} es negativo.")
        _exigir(math.isfinite(p.altura_acum) and p.altura_acum >= 0,
                f"{p.nombre} está por debajo de la base: la altura se mide desde ahí.")
        _exigir(all(x is None or _positivo(x) for x in (p.Lx, p.Ly)),
                f"Las medidas en planta de {p.nombre} tienen que ser mayores que cero.")
    _exigir(any(p.peso * p.altura_acum > 0 for p in pisos),
            "Hace falta al menos un piso con peso y con altura (medida desde la base).")


def _sa(T: float, SMS: float, SM1: float, Ts: float, TL: Optional[float]) -> float:
    """Sa/I del espectro de A.2.6 desde la meseta en adelante. Sin TL no se baja
    por la rama de 1/T², que es la que puede quedar por debajo de la norma."""
    if T <= Ts:
        return SMS                            # meseta 2.5·Aa·Fa          (A.2.6-3)
    if TL is None or T <= TL:
        return 1.2 * SM1 / T                  # 1.2·Av·Fv/T               (A.2.6-1)
    return 1.2 * SM1 * TL / T**2              # 1.2·Av·Fv·TL/T²           (A.2.6-5)


def fhe_permitida(Aa: float, Av: float, I: float, suelo: str, T: float, TC: float,
                  niveles: int, altura: float, irregular: bool = False) -> dict:
    """¿Se puede usar la fuerza horizontal equivalente? (A.3.4.2.1)

    Devuelve {permitida, literal, motivo}. Se permite (a) en amenaza baja; (b) en
    amenaza intermedia para el grupo de uso I; (c) si es regular, hasta 20 niveles
    y 60 m, salvo en suelo D, E o F con T > 2·TC; (d) si es irregular, hasta 6
    niveles y 18 m. No mira el (e), una estructura flexible sobre otra rígida. Si
    no se permite va análisis dinámico (A.3.4.2.2)."""
    def dice(literal, motivo):
        return {"permitida": literal is not None, "literal": literal, "motivo": motivo}

    zona = zona_amenaza(Aa, Av)
    if zona == "baja":
        return dice("a", "zona de amenaza sísmica baja")
    if zona == "intermedia" and I <= 1.0:
        return dice("b", "grupo de uso I en amenaza sísmica intermedia")
    n_max, h_max = (6, 18.0) if irregular else (20, 60.0)
    tipo = "irregular" if irregular else "regular"
    if niveles > n_max or altura > h_max + 1e-6:
        return dice(None, f"{niveles} niveles y {altura:.1f} m, y un edificio {tipo} "
                          f"llega hasta {n_max} niveles y {h_max:.0f} m")
    if not irregular and suelo in ("D", "E", "F") and T > 2.0 * TC + 1e-9:
        return dice(None, f"suelo {suelo} con T = {T:.2f} s, más de 2·TC = {2.0 * TC:.2f} s")
    return dice("d" if irregular else "c",
                f"{tipo} de {niveles} niveles y {altura:.1f} m")


def calcular_fhe(
    Aa: float,
    Av: float,
    suelo: str,           # "A"-"F"
    I: float,
    R: float,
    T: float,             # período fundamental (s)
    pisos: list,          # lista de StoreyInput, en cualquier orden
    TL: Optional[float] = None,   # si None → 2.4·Fv (NSR-10 A.2.6.1.2)
    Fa_manual: Optional[float] = None,
    Fv_manual: Optional[float] = None,
    sistema: Optional[str] = None,
) -> FHEResultado:
    """Fuerza horizontal equivalente (Capítulo A.4).

    `sistema` es el nombre del sistema estructural (sirven los de
    `nsr10_data.SISTEMAS`). Con él sale Ta, y el período se recorta a Cu·Ta como
    manda A.4.2.1: un modelo muy flexible da un T largo que baja el cortante de
    base hasta la mitad o menos. Sin él no hay con qué revisarlo; si T cae en la
    rama que baja, el resultado lo avisa.

    Cada piso con medidas en planta trae el momento de la torsión accidental,
    `Mt_x` y `Mt_y` (kN·m), con el sismo en X y en Y: 0.05·(medida perpendicular)·Fx
    (A.3.6.7.1). Va con los dos signos y, con irregularidad 1aP o 1bP, multiplicado
    por `amplificacion_torsion`. Sin medidas es None, y hay que ponerla en el modelo.

    `avisos` también dice cuando el método no se permite ni para un edificio
    regular (`fhe_permitida`). No están acá las irregularidades ni el límite de
    altura del sistema: R entra ya reducido."""
    _revisar_datos(Aa, Av, suelo, I, R, T, pisos, Fa_manual, Fv_manual)

    # ── Coeficientes de sitio ─────────────────────────────────────────────────
    Fa = Fa_manual if Fa_manual is not None else _interpolar(FA_TABLE, FA_AA, suelo, Aa)
    Fv = Fv_manual if Fv_manual is not None else _interpolar(FV_TABLE, FV_AV, suelo, Av)

    # ── Espectro NSR-10 A.2.6 (fórmulas EXACTAS del Título A) ────────────────
    #   Meseta:      Sa = 2.5·Aa·Fa·I              (T0 ≤ T ≤ TC)
    #   Descendente: Sa = 1.2·Av·Fv·I / T          (TC < T ≤ TL)
    #   Largo:       Sa = 1.2·Av·Fv·TL·I / T²      (T > TL)
    #   T0 = 0.1·Av·Fv/(Aa·Fa) · TC = 0.48·Av·Fv/(Aa·Fa) · TL = 2.4·Fv
    SMS  = 2.5 * Aa * Fa           # meseta (sin I)
    SM1  = Av * Fv
    T0   = 0.1 * SM1 / (Aa * Fa)
    Ts   = 0.48 * SM1 / (Aa * Fa)  # TC de la norma (nombre Ts por compat.)
    if TL is None:
        TL = 2.4 * Fv              # A.2.6.1.2
    _exigir(_positivo(TL) and TL >= Ts, f"TL no puede ser menor que TC = {Ts:.3f} s.")

    # ── Período: no puede pasar de Cu·Ta (A.4.2.1) ───────────────────────────
    avisos = []
    T_dado, Ta, Cu, T_max = T, None, None, None
    hn = max(p.altura_acum for p in pisos)
    if fila_periodo(sistema):
        Ta, Cu = periodo_aproximado(sistema, hn), cu_periodo(Av, Fv)
        T_max = Cu * Ta
        if T > T_max:
            avisos.append(f"T = {T:.3f} s pasa del tope Cu·Ta = {Cu:.3f}·{Ta:.3f} = "
                          f"{T_max:.3f} s (A.4.2.1): se calculó con {T_max:.3f} s.")
            T = T_max
    elif T > Ts:
        avisos.append("El tope del período, T ≤ Cu·Ta (A.4.2.1), no se revisó: falta un "
                      "`sistema` que esté en la Tabla A.4.2-1. Si T lo pasa, el cortante "
                      "de base queda corto.")
    permiso = fhe_permitida(Aa, Av, I, suelo, T_dado, Ts, altura=hn,
                            niveles=len({round(p.altura_acum, 3) for p in pisos
                                         if p.altura_acum > 0}))
    if not permiso["permitida"]:
        avisos.append("La fuerza horizontal equivalente no se permite (A.3.4.2.1): "
                      f"{permiso['motivo']}. Va análisis dinámico.")

    # ── Coeficiente sísmico Cs = Sa·I/R (A.4.3.1 con A.2.6) ──────────────────
    Cs = _sa(T, SMS, SM1, Ts, TL) * I / R

    # NSR-10 no define un Cs mínimo tipo ASCE (0.044·SMS); el espectro A.2.6
    # gobierna directamente. Se mantiene el campo en 0 por compatibilidad.
    Cs_min = 0.0
    Cs_max = SMS * I / R           # tope físico (meseta reducida)
    Cs_gov = min(Cs, Cs_max)

    # Coeficiente elástico: el espectro en el período del edificio, sin R.
    C_elastico = Cs_gov * R

    # ── Peso sísmico total ────────────────────────────────────────────────────
    W = sum(p.peso for p in pisos)
    V = Cs_gov * W

    # ── Exponente k (NSR-10 A.4.3.2) ─────────────────────────────────────────
    k = min(max(0.75 + 0.5 * T, 1.0), 2.0)

    # ── Distribución de fuerzas por piso (NSR-10 A.4.3.2) ────────────────────
    # El cortante de un piso suma las fuerzas de ese nivel para arriba, mirando
    # la altura y no el lugar en la lista.
    wh = [p.peso * p.altura_acum ** k for p in pisos]
    Fx = [V * x / sum(wh) for x in wh]
    resultados_pisos = [{
        "piso":       p.nombre,
        "h_acum":     p.altura_acum,
        "Wi":         p.peso,
        "Wi_hi_k":    x,
        "Fx":         F,
        "Vi":         sum(f for f, q in zip(Fx, pisos)
                          if q.altura_acum >= p.altura_acum - 1e-6),
        "Mt_x":       None if p.Ly is None else 0.05 * p.Ly * F,
        "Mt_y":       None if p.Lx is None else 0.05 * p.Lx * F,
    } for p, x, F in zip(pisos, wh, Fx)]

    return FHEResultado(
        Aa=Aa, Av=Av, Fa=Fa, Fv=Fv,
        SMS=SMS, SM1=SM1, T0=T0, Ts=Ts, TL=TL,
        T=T, I=I, R=R,
        Cs=Cs, Cs_min=Cs_min, Cs_max=Cs_max, Cs_gov=Cs_gov,
        C_elastico=C_elastico,
        W=W, V=V,
        pisos=resultados_pisos,
        k=k,
        T_dado=T_dado, Ta=Ta, Cu=Cu, T_max=T_max, avisos=avisos,
    )


def amplificacion_torsion(delta_max: float, delta_prom: float) -> float:
    """Ax de un piso con irregularidad torsional, 1aP o 1bP (A.3.6-2): lo que multiplica a
    su torsión accidental. (δmáx/(1.2·δprom))², entre 1 y 3, con el desplazamiento mayor
    del piso y el promedio de los de sus extremos."""
    _exigir(_positivo(delta_prom) and delta_max >= delta_prom,
            "δmáx y δprom son desplazamientos del mismo piso: positivos y δmáx ≥ δprom.")
    return min(max((delta_max / (1.2 * delta_prom)) ** 2, 1.0), 3.0)


def espectro_nsr10(SMS: float, SM1: float, T0: float, Ts: float,
                   TL: Optional[float] = None, n_pts: int = 300, I: float = 1.0):
    """Devuelve (T[], Sa[]) del espectro de diseño NSR-10 A.2.6 (exacto).

    `I` es el coeficiente de importancia, que va en todas las ramas; `SMS` y `SM1`
    entran sin él, como los da `calcular_fhe`. Pasale el `TL` del resultado: sin
    TL la curva sigue en 1/T, que nunca queda por debajo de la norma. La rampa de
    T < T0 es solo para los modos distintos del fundamental (A.2.6.1.3).
    """
    T_arr = np.linspace(0.0, max(4.0 if TL is None else min(4.0, TL * 1.2), Ts * 2.5), n_pts)
    Sa = [SMS * (0.4 + 0.6 * t / T0) if t < T0 else _sa(t, SMS, SM1, Ts, TL) for t in T_arr]
    return T_arr, np.array(Sa) * I


def periodo_aproximado(sistema: str, hn: float) -> float:
    """Período aproximado NSR-10 A.4.2.2: Ta = Ct · hn^α (Tabla A.4.2-1).

    El (Ct, α) lo resuelve `nsr10_data.coef_periodo`, que es la ÚNICA fuente.
    Esto ANTES buscaba la clave de COEF_PERIODO como subcadena del nombre del
    sistema, y esa copia se había desviado: la clave está en plural («Muros de
    concreto») y los sistemas de la suite se llaman en singular, así que «Muro
    de concreto», «Dual» y «Combinado» no emparejaban con NINGUNA clave y caían
    al default de pórtico (0.047, 0.9) en vez del de muros (0.049, 0.75).

    Iba en contra de la seguridad: el período salía ~60 % más largo, caía en la
    rama descendente del espectro y el cortante sísmico quedaba corto un 32 %
    en un edificio de muros de 30 m y un 44 % a 60 m. Por debajo de ~15 m los
    dos períodos caen en la meseta y el error no se ve — por eso pasó
    desapercibido. Lo fija tests/test_fhe.py::TestPeriodoAproximado.

    La aplicación privada ya había fallado sobre esto (auditoría 2026-07-05,
    AUD/eng-sismico-14 AUD-02) y allá la función se BORRÓ por código muerto. El
    bug sobrevivió en ESTE repositorio precisamente porque nadie la llama: el
    espejo público se quedó con la copia mala un mes más. Acá se conserva como
    envoltura fina sobre la fuente única, igual que `zapatas._as_flexion` sobre
    `flexion.as_flexion` — lo que no se admite es una segunda implementación,
    no una segunda firma.
    """
    Ct, alfa = coef_periodo(sistema)
    return Ct * (hn ** alfa)
