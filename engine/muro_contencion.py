"""
Muro de contención en VOLADIZO — estabilidad externa y presiones de contacto.

Hermano de `zapatas.py`: mismo tipo de problema (algo apoyado en suelo que no
puede volcarse, deslizarse ni exceder la capacidad portante), pero con empuje
horizontal de tierras en lugar de carga vertical de columna.

FLUJO
    1. Coeficientes de empuje Ka y Kp (Rankine, relleno horizontal)
    2. Empuje activo del relleno + el de la sobrecarga
    3. Pesos del muro y del relleno sobre el talón, con sus brazos
    4. Chequeos: volcamiento, deslizamiento, y presiones en la base
    5. Acero de la pantalla, la punta y el talón, con las cargas mayoradas

CRITERIOS Y DE DÓNDE SALEN
    FS volcamiento    ≥ 3.0   tabla H.6.9-1
    FS deslizamiento  ≥ 1.6   tabla H.6.9-1
    e/B               ≤ 1/6   tabla H.6.9-1
    desplante         ≥ 1 m   bajo el terreno del frente, H.6.7(a)
    σmáx ≤ σadm               capacidad admisible del estudio de suelos

    El empuje pasivo de la punta no cuenta para el deslizamiento (H.6.7(b)): ese
    suelo se puede excavar después y nadie se entera. `usar_pasivo=True` lo suma
    en los factores que se informan, para comparar con hojas de terceros; el
    veredicto del deslizamiento sale siempre sin él.

    La sobrecarga es variable: empuja y no se cuenta como peso estabilizador.

    Agua detrás (H.6.5): `altura_agua` y `gamma_sat` (ambos opcionales, 0 = sin agua). El
    relleno bajo el nivel empuja con γ' y pesa γsat; el agua empuja por completo; la subpresión
    resta del deslizamiento y suma al volcamiento. Con sismo no se calcula.

VALIDACIÓN
    Contra un banco de calibración armado sobre hojas de cálculo profesionales
    de terceros. Ese banco NO está en este repositorio (vive en un proyecto
    privado): los valores que importan quedaron INLINE en
    tests/test_muro_contencion.py, para que la batería corra sola.

    OJO con las hojas de terceros: varias usan un Ka que NO sale de Rankine con
    su propio φ (una hoja de gaviones declara φ=25° y usa Ka=0.51 cuando
    Rankine da 0.406). Por eso `empuje_activo` acepta `ka` explícito: para
    comparar contra esas hojas hay que pasarles SU Ka, no recalcularlo.

UNIDADES (las de obra): longitudes en m, γ en Tn/m³, fuerzas en Tn/m de muro,
momentos en Tn·m/m, presiones y cohesión en Tn/m².

Módulo PURO.
"""
from __future__ import annotations

import math

from engine import estabilidad_global, flexion
from engine.despiece import BARRAS, DB_CM, NUM_BARRA

GAMMA_CONCRETO = 2.4        # Tn/m³
GAMMA_AGUA = estabilidad_global.GAMMA_AGUA   # Tn/m³, la del análisis global

# Estabilidad en condición estática (tabla H.6.9-1 y H.6.7)
FS_VOLCAMIENTO_MIN = 3.0
FS_DESLIZAMIENTO_MIN = 1.6
E_B_MAX = 1.0 / 6.0          # excentricidad sobre el ancho de la base
DESPLANTE_MIN = 1.0          # m bajo el terreno del frente

# Combinaciones de C.9.2.1, con el Decreto 092 de 2011: factores de D, L y E. La C.9-7
# también se mira sin sismo, porque «debe investigarse el efecto de una o más cargas que
# no actúan simultáneamente».
COMBINACIONES = (("C.9-1", 1.4, 0.0, 0.0), ("C.9-2", 1.2, 1.6, 0.0),
                 ("C.9-7 sin sismo", 0.9, 0.0, 0.0),
                 ("C.9-5", 1.2, 1.0, 1.0), ("C.9-7", 0.9, 0.0, 1.0))
# El relleno es H, por su empuje y por su peso (C.2.1). Entra en todas (C.9.2.7).
FACTOR_H = 1.6
FACTOR_H_ALIVIA = 0.9

# φ y las cuantías de norma se piden a `flexion`, que es la fuente única
# del repo. Estaban re-declaradas acá y en otros dos módulos.
from engine.flexion import PHI_CORTE, PHI_FLEX  # noqa: F401

# Cuantías mínimas
RHO_MIN_VERTICAL = 0.0012    # muros, refuerzo vertical (C.14.3.2)
RHO_MIN_HORIZONTAL = 0.0020  # muros, refuerzo horizontal (C.14.3.3)

# Recubrimiento libre (C.7.7.1), hasta el borde de la barra
RECUBRIMIENTO_ZAPATA_CM = 7.5    # colocada contra el suelo
RECUBRIMIENTO_PANTALLA_CM = 5.0  # encofrada y en contacto con el relleno

DRENAJE_H65 = ("H.6.5: el muro lleva filtros y drenaje siempre. Con el drenaje el agua "
               "no empuja; esta cuenta la suma porque es lo que queda si el drenaje "
               "falla o no llega.")


# ══════════════════════════════════════════════════════════════════════════════
# EMPUJES
# ══════════════════════════════════════════════════════════════════════════════

def ka_rankine(phi_grados: float) -> float:
    """Ka = tan²(45 − φ/2). Rankine, relleno horizontal, muro liso y vertical. Solo si el muro
    se puede mover: si no, `k0_reposo`."""
    if not 0 < phi_grados < 90:
        raise ValueError(f"φ fuera de rango: {phi_grados}")
    return math.tan(math.radians(45.0 - phi_grados / 2.0)) ** 2


def k0_reposo(phi_grados: float, rsc: float = 1.0, beta_grados: float = 0.0) -> float:
    """Coeficiente en reposo: (1 − sen φ)·RSC^(sen φ)·(1 + sen β), H.6.4-3 a H.6.4-5.

    Es lo menos que empuja el suelo contra un muro que no se puede mover, como los
    perimetrales de un sótano (H.6.4.4); aparte van la compactación y las estructuras
    vecinas. Con φ de 30° es 1.5 veces el activo, que pide que el muro ceda entre 0.001·H y
    0.02·H según el suelo (Tabla H.6.4-1). Se pasa como `ka` en este módulo.
    `rsc` = relación de sobreconsolidación; `beta_grados` = la pendiente del terreno, positiva
    si sube al alejarse del muro."""
    if not 0 < phi_grados < 90:
        raise ValueError(f"φ fuera de rango: {phi_grados}")
    if not rsc >= 1.0:
        raise ValueError(f"rsc = {rsc}: la relación de sobreconsolidación no baja de 1")
    if not abs(beta_grados) <= phi_grados:
        raise ValueError(f"la pendiente del terreno, {beta_grados}°, no puede pasar de φ")
    sen_phi = math.sin(math.radians(phi_grados))
    return (1.0 - sen_phi) * rsc ** sen_phi * (1.0 + math.sin(math.radians(beta_grados)))


def kp_rankine(phi_grados: float) -> float:
    """Kp = tan²(45 + φ/2). Es el recíproco exacto de Ka."""
    if not 0 < phi_grados < 90:
        raise ValueError(f"φ fuera de rango: {phi_grados}")
    return math.tan(math.radians(45.0 + phi_grados / 2.0)) ** 2


def empuje_activo(H: float, gamma: float, phi_grados: float = 0.0,
                  q: float = 0.0, ka: float | None = None,
                  hw: float = 0.0, gamma_sat: float | None = None) -> dict:
    """Empuje activo total sobre una pantalla de altura H, con agua detrás (H.6.5).

    Sin agua (hw = 0) es el empuje de siempre. Con el nivel del agua a `hw` sobre el fondo
    de H, el relleno seco empuja con γ y el saturado con γ' = γsat − γw; además está el empuje
    del agua completo:
        seco        ½·Ka·γ·(H − hw)²                brazo hw + (H − hw)/3
        saturado    Ka·γ·(H − hw)·hw + ½·Ka·γ'·hw²  brazos hw/2 y hw/3
        agua        ½·γw·hw²                        brazo hw/3
        sobrecarga  Ka·q·H                          en toda la altura, brazo H/2

    `Ea` es el del suelo (seco más saturado); `Eagua`, el del agua. Los momentos van respecto
    del fondo de H, en Tn·m/m: `M_suelo`, `M_agua`, `M_q`; `M_volcador` es su suma.

    Args:
        H:           altura sobre la que actúa el empuje [m]
        gamma:       peso específico del relleno sobre el agua [Tn/m³]
        phi_grados:  ángulo de fricción interna; se ignora si se pasa `ka`
        q:           sobrecarga uniforme sobre el relleno [Tn/m²]
        ka:          coeficiente explícito: el `k0_reposo` de un muro que no se puede
                     mover, o el de una hoja que no usa Rankine. None = desde φ.
        hw:          nivel del agua sobre el fondo de H [m]; 0 = sin agua
        gamma_sat:   peso específico del relleno saturado [Tn/m³]; obligatorio con agua
    """
    flexion.revisar_numeros(H=H, gamma=gamma, q=q, hw=hw)
    if H <= 0:
        raise ValueError("H debe ser > 0")
    _validar_agua(H, hw, gamma, gamma_sat)
    k = ka_rankine(phi_grados) if ka is None else ka
    gp = (gamma_sat - GAMMA_AGUA) if hw else 0.0
    hs = H - hw

    Ea_seco = 0.5 * k * gamma * hs * hs
    Esat = k * gamma * hs * hw + 0.5 * k * gp * hw * hw
    Eagua = 0.5 * GAMMA_AGUA * hw * hw
    Eq = k * q * H
    Ea = Ea_seco + Esat
    E = Ea + Eagua + Eq

    M_suelo = (Ea_seco * (hw + hs / 3.0) + k * gamma * hs * hw * (hw / 2.0)
               + 0.5 * k * gp * hw * hw * (hw / 3.0))
    M_agua = Eagua * hw / 3.0
    M_q = Eq * H / 2.0
    M = M_suelo + M_agua + M_q
    brazo = M / E if E else 0.0

    return {"ka": k, "Ea": Ea, "Ea_seco": Ea_seco, "Esat": Esat, "Eagua": Eagua, "Eq": Eq,
            "E": E, "brazo": brazo, "M_suelo": M_suelo, "M_agua": M_agua, "M_q": M_q,
            "M_volcador": M}


def empuje_pasivo(D: float, gamma: float, phi_grados: float,
                  c: float = 0.0, kp: float | None = None) -> dict:
    """Empuje pasivo delante de la punta, sobre la profundidad de empotramiento D.

        Ep = ½·Kp·γ·D²  +  2·c·√Kp·D

    El segundo término es el aporte de la cohesión. Se devuelve aparte porque
    muchos diseñadores lo desprecian: la cohesión de un relleno superficial no
    es confiable en el tiempo. Con `kp` explícito no se usa `phi_grados`: sirve para el
    Kpe del sismo.
    """
    if D < 0:
        raise ValueError("D no puede ser negativo")
    kp = kp_rankine(phi_grados) if kp is None else kp
    Ep_friccion = 0.5 * kp * gamma * D * D
    Ep_cohesion = 2.0 * c * math.sqrt(kp) * D
    return {"kp": kp, "Ep_friccion": Ep_friccion, "Ep_cohesion": Ep_cohesion,
            "Ep": Ep_friccion + Ep_cohesion, "brazo": D / 3.0}


# ══════════════════════════════════════════════════════════════════════════════
# GEOMETRÍA Y PESOS
# ══════════════════════════════════════════════════════════════════════════════

def pesos_muro(H: float, t_zapata: float, L_base: float, a_punta: float,
               t_pantalla: float, gamma_relleno: float,
               gamma_concreto: float = GAMMA_CONCRETO,
               q: float = 0.0, altura_agua: float = 0.0,
               gamma_sat: float | None = None) -> dict:
    """Pesos estabilizadores y sus momentos respecto de la PUNTA (x=0).

    Se divide en tres piezas, cada una con su centroide medido desde la punta (`brazo`) y
    desde el fondo de la zapata (`altura`):
        zapata     todo el ancho L_base
        pantalla   rectángulo de espesor t_pantalla, arranca en a_punta
        relleno    lo que queda sobre el talón, hasta la altura libre; bajo el nivel del
                   agua pesa γsat y sobre él, γ

    Args:
        H:           altura TOTAL del muro (pantalla + zapata) [m]
        t_zapata:    espesor de la zapata [m]
        L_base:      ancho total de la base [m]
        a_punta:     longitud de la punta, del borde al inicio de la pantalla [m]
        t_pantalla:  espesor medio de la pantalla [m]
        q:           sobrecarga sobre el talón [Tn/m²]
        altura_agua: nivel del agua sobre el fondo de la zapata [m]; 0 = sin agua
        gamma_sat:   peso específico del relleno saturado [Tn/m³]; obligatorio con agua
    """
    flexion.revisar_numeros(H=H, t_zapata=t_zapata, L_base=L_base, a_punta=a_punta,
                            t_pantalla=t_pantalla, gamma_relleno=gamma_relleno,
                            gamma_concreto=gamma_concreto, q=q)
    if min(t_zapata, t_pantalla) <= 0:
        raise ValueError("t_zapata y t_pantalla deben ser > 0")
    h_pantalla = H - t_zapata
    if h_pantalla <= 0:
        raise ValueError("t_zapata no puede ser mayor o igual que H")
    L_talon = L_base - a_punta - t_pantalla
    if L_talon < 0:
        raise ValueError("la punta y la pantalla no caben en L_base")
    _validar_agua(H, altura_agua, gamma_relleno, gamma_sat)

    # Relleno del talón: el tramo bajo el agua va saturado (y su centroide sube y baja).
    gsat = gamma_relleno if gamma_sat is None else gamma_sat
    sat = min(max(altura_agua - t_zapata, 0.0), h_pantalla)
    seco = h_pantalla - sat
    w_relleno = seco * gamma_relleno + sat * gsat          # Tn/m² de talón
    altura_relleno = t_zapata + ((seco * gamma_relleno * (sat + seco / 2.0)
                                  + gsat * sat * sat / 2.0) / w_relleno
                                 if w_relleno else h_pantalla / 2.0)

    piezas = [
        ("zapata",   L_base * t_zapata * gamma_concreto,     L_base / 2.0,
                     t_zapata / 2.0),
        ("pantalla", t_pantalla * h_pantalla * gamma_concreto,
                     a_punta + t_pantalla / 2.0, t_zapata + h_pantalla / 2.0),
        ("relleno",  L_talon * w_relleno,
                     a_punta + t_pantalla + L_talon / 2.0, altura_relleno),
    ]
    if q > 0 and L_talon > 0:
        piezas.append(("sobrecarga", q * L_talon,
                       a_punta + t_pantalla + L_talon / 2.0, H))

    detalle = [{"pieza": n, "W": w, "brazo": b, "altura": h, "M": w * b}
               for n, w, b, h in piezas]
    W = sum(d["W"] for d in detalle)
    M = sum(d["M"] for d in detalle)
    return {"W": W, "M_estabilizador": M, "x_resultante": (M / W if W else 0.0),
            "L_talon": L_talon, "h_pantalla": h_pantalla, "detalle": detalle,
            "w_relleno_m2": w_relleno}


# ══════════════════════════════════════════════════════════════════════════════
# CHEQUEOS
# ══════════════════════════════════════════════════════════════════════════════

def presiones_base(W: float, M_neto: float, L_base: float) -> dict:
    """Presiones en los extremos de la base, con la resultante a x = M_neto/W.

        e = L/2 − x                        excentricidad respecto del centro
        e ≤ L/6  →  σ = W/L · (1 ± 6e/L)   toda la base comprimida
        e > L/6  →  σmáx = 2W/(3·a)        se despega: distribución triangular

    `a` es la distancia de la resultante al borde que tiene más cerca: la punta si e es
    positiva, el talón si es negativa.

    Que se despegue no es automáticamente un error, pero es una bandera: la
    práctica corriente pide la resultante dentro del tercio central.
    """
    if L_base <= 0 or W <= 0:
        raise ValueError("L_base y W deben ser > 0")
    x = M_neto / W
    e = L_base / 2.0 - x
    dentro_tercio = abs(e) <= L_base / 6.0

    if dentro_tercio:
        sigma_max = W / L_base * (1.0 + 6.0 * abs(e) / L_base)
        sigma_min = W / L_base * (1.0 - 6.0 * abs(e) / L_base)
        contacto = (0.0, L_base)
    else:
        borde = max(min(x, L_base - x), 0.0)
        sigma_max = 2.0 * W / (3.0 * borde) if borde > 0 else float("inf")
        sigma_min = 0.0
        contacto = (0.0, 3.0 * borde) if e > 0 else (L_base - 3.0 * borde, L_base)

    return {"x_resultante": x, "excentricidad": e,
            "dentro_tercio_central": dentro_tercio,
            "sigma_max": sigma_max, "sigma_min": sigma_min,
            # en los extremos del tramo que toca el suelo, medido desde la punta
            "sigma_punta": sigma_max if e >= 0 else sigma_min,
            "sigma_talon": sigma_min if e >= 0 else sigma_max, "contacto": contacto}


def _validar_agua(H: float, hw: float, gamma: float, gamma_sat: float | None) -> None:
    """Rechaza lo que no tiene sentido con agua detrás del muro (H.6.5)."""
    if not 0 <= hw <= H:
        raise ValueError(f"altura_agua debe estar entre 0 y H = {H} m: {hw}")
    if hw > 0:
        if gamma_sat is None:
            raise ValueError("con agua detrás hace falta gamma_sat (Tn/m³)")
        if gamma_sat < max(gamma, GAMMA_AGUA):
            raise ValueError(f"gamma_sat = {gamma_sat} no puede ser menor que gamma_relleno "
                             f"({gamma}) ni que el del agua ({GAMMA_AGUA})")


def _exigir_cimentacion(d_llave: float, phi: float | None, gamma: float | None,
                        **suelo) -> None:
    """Los datos del suelo de cimentación (`suelo`), y los de la llave si la hay."""
    flexion.revisar_numeros(d_llave=d_llave, **suelo)
    if d_llave > 0 and (phi is None or gamma is None):
        raise ValueError("la llave empuja contra el suelo de cimentación: faltan "
                         "phi_cimentacion y gamma_cimentacion")


def _revisar_kh(kh: float, kv: float) -> None:
    """`kh` va sin signo, porque el sismo empuja hacia afuera; `kv` sí lo lleva."""
    flexion.revisar_numeros({"kv": kv}, kh=kh)


def _sin_sismo_con_agua(kh: float, hw: float) -> None:
    """Con sismo y agua no hay cuenta: Mononobe-Okabe no incluye el empuje hidrodinámico."""
    if kh and hw:
        raise ValueError("con sismo no hay empuje del agua (Mononobe-Okabe no lo incluye): "
                         "con agua detrás el cálculo no va con kh > 0")


def _presion_caso(W: float, M_neto: float, U: float, M_U: float, L_base: float) -> dict:
    """Presiones de un caso. σ se calcula con la carga total, sin restarle la subpresión: es
    lo conservador y es la presión que carga la zapata. La excentricidad sale de la resultante
    efectiva, W − U, con el momento de la subpresión (H.6.5)."""
    p = presiones_base(W, M_neto, L_base)
    if U:
        e = L_base / 2.0 - (M_neto - M_U) / (W - U) if W > U else math.inf
        p["excentricidad"] = e
        p["dentro_tercio_central"] = abs(e) <= L_base / 6.0
    return p


def _peor_caso(casos: dict, L_base: float, e_B_max: float) -> tuple[dict, dict]:
    """Presiones y excentricidad que mandan entre las posiciones de la sobrecarga."""
    nombre = max(casos, key=lambda k: casos[k]["sigma_max"])
    presiones = {**casos[nombre], "sobrecarga": nombre}
    nombre = max(casos, key=lambda k: abs(casos[k]["excentricidad"]))
    e_B = abs(casos[nombre]["excentricidad"]) / L_base
    return presiones, {"e": casos[nombre]["excentricidad"], "e_B": e_B,
                       "maximo": e_B_max, "cumple": e_B <= e_B_max + 1e-9,
                       "sobrecarga": nombre}


def _desplante(D: float) -> dict:
    """H.6.7(a). Con D = 0 no se dio el dato: no se revisa y `cumple` es None."""
    return {"D": D, "minimo": DESPLANTE_MIN,
            "cumple": D >= DESPLANTE_MIN if D > 0 else None}


def _veredicto(chequeos: dict) -> dict:
    """`no_cumple` y `falta`, los nombres de lo que falla y de lo que no se pudo revisar.
    `cumple_todo` es True, False o, si nada falla pero falta un dato, None."""
    no_cumple, falta = ([k.replace("_", " ") for k, c in chequeos.items() if c["cumple"] is x]
                        for x in (False, None))
    return {"no_cumple": no_cumple, "falta": falta,
            "cumple_todo": False if no_cumple else None if falta else True}


def verificar(H: float, t_zapata: float, L_base: float, a_punta: float,
              t_pantalla: float, gamma_relleno: float, phi_grados: float,
              sigma_adm: float, mu_friccion: float,
              q: float = 0.0, D_empotramiento: float = 0.0,
              cohesion: float = 0.0, usar_pasivo: bool = False,
              gamma_concreto: float = GAMMA_CONCRETO,
              ka: float | None = None, altura_agua: float = 0.0,
              gamma_sat: float | None = None, d_llave: float = 0.0,
              phi_cimentacion: float | None = None,
              gamma_cimentacion: float | None = None) -> dict:
    """Estabilidad externa completa del muro en voladizo.

    Devuelve cada chequeo con su valor, su mínimo y su veredicto, más el detalle de
    empujes y pesos para poder rastrear de dónde salió cada número.

    Con agua (H.6.5): el relleno bajo el nivel empuja y pesa como saturado, se suma el
    empuje del agua y la subpresión ocupa la base. La subpresión (U = ½·γw·hw·L, triangular,
    0 en la punta por el frente drenado) suma momento de volcamiento, resta peso en el
    deslizamiento y corre la resultante efectiva de e/B; σmáx se mira con la carga total. Lo
    que pone el agua va en `agua`. H.6.5 pide drenaje siempre: va en `drenaje`.

    Args:
        mu_friccion:      coeficiente de fricción base-suelo (típico tan(φ) o 0.5)
        D_empotramiento:  profundidad de la base bajo el terreno del frente [m]. Con
                          0 el desplante no se revisa: `desplante.cumple` es None
        usar_pasivo:      suma el pasivo a los factores que se informan; el veredicto
                          del deslizamiento sale sin él (H.6.7(b))
        ka:               Ka explícito: `k0_reposo` si el muro no se puede mover, o el de una
                          hoja que no usa Rankine
        altura_agua:      nivel del agua detrás del muro sobre el fondo de la zapata [m];
                          0 = sin agua
        gamma_sat:        peso específico del relleno saturado [Tn/m³]; obligatorio con agua
        d_llave:          altura de la llave bajo la zapata [m]. Pide `phi_cimentacion` y
                          `gamma_cimentacion`, del suelo contra el que empuja (el sumergido, si
                          está bajo el agua); `cohesion` también es la de ese suelo
    """
    _validar_agua(H, altura_agua, gamma_relleno, gamma_sat)
    _exigir_cimentacion(d_llave, phi_cimentacion, gamma_cimentacion, sigma_adm=sigma_adm,
                        mu_friccion=mu_friccion, D_empotramiento=D_empotramiento,
                        cohesion=cohesion, q=q)
    llave = llave_cortante(d_llave, 0.0, gamma_cimentacion, phi_cimentacion, cohesion)
    act = empuje_activo(H, gamma_relleno, phi_grados, q=q, ka=ka,
                        hw=altura_agua, gamma_sat=gamma_sat)
    pes = pesos_muro(H, t_zapata, L_base, a_punta, t_pantalla,
                     gamma_relleno, gamma_concreto, altura_agua=altura_agua,
                     gamma_sat=gamma_sat)
    U = 0.5 * GAMMA_AGUA * altura_agua * L_base          # subpresión, Tn/m
    M_U = U * 2.0 * L_base / 3.0                         # a 2L/3 de la punta

    pas = empuje_pasivo(D_empotramiento, gamma_relleno, phi_grados, cohesion) \
        if D_empotramiento > 0 else {"kp": kp_rankine(phi_grados), "Ep": 0.0,
                                      "Ep_friccion": 0.0, "Ep_cohesion": 0.0,
                                      "brazo": 0.0}
    Ep_util = pas["Ep"] if usar_pasivo else 0.0

    # Volcamiento respecto de la punta: el agua y la subpresión vuelcan
    M_est = pes["M_estabilizador"] + (Ep_util * pas["brazo"] if usar_pasivo else 0.0)
    M_volc = act["M_volcador"] + M_U
    fs_vol = M_est / M_volc if M_volc else float("inf")

    # Deslizamiento: la llave y la fricción sobre el peso que queda después de la subpresión
    F_base = (pes["W"] - U) * mu_friccion + llave["delta_Ep"]
    F_resistente = F_base + Ep_util
    fs_desl, fs_sin_pasivo = (F / act["E"] if act["E"] else float("inf")
                              for F in (F_resistente, F_base))

    # Presiones y excentricidad: la sobrecarga puede no estar, quedar solo detrás del
    # talón (empuja y no pesa) o cubrir todo el relleno. Manda la peor en cada chequeo;
    # para los dos factores de arriba siempre es la segunda.
    casos = {"sin sobrecarga": _presion_caso(pes["W"], M_est - (act["M_volcador"] - act["M_q"]),
                                             U, M_U, L_base)}
    if q > 0:
        W_q = q * pes["L_talon"]
        M_q = W_q * (L_base - pes["L_talon"] / 2.0)
        casos["detrás del talón"] = _presion_caso(
            pes["W"], M_est - act["M_volcador"], U, M_U, L_base)
        casos["en todo el relleno"] = _presion_caso(
            pes["W"] + W_q, M_est + M_q - act["M_volcador"], U, M_U, L_base)
    pres, exc = _peor_caso(casos, L_base, E_B_MAX)

    chequeos = {
        "volcamiento": {"FS": fs_vol, "minimo": FS_VOLCAMIENTO_MIN,
                        "cumple": fs_vol >= FS_VOLCAMIENTO_MIN,
                        "M_estabilizador": M_est,
                        "M_volcador": M_volc},
        "deslizamiento": {"FS": fs_desl, "FS_sin_pasivo": fs_sin_pasivo,
                          "minimo": FS_DESLIZAMIENTO_MIN,
                          "cumple": fs_sin_pasivo >= FS_DESLIZAMIENTO_MIN,
                          "aporte_llave": llave["delta_Ep"],
                          "F_resistente": F_resistente, "F_actuante": act["E"]},
        "excentricidad": exc,
        "capacidad_portante": {"sigma_max": pres["sigma_max"],
                               "sigma_adm": sigma_adm,
                               "cumple": pres["sigma_max"] <= sigma_adm},
        "desplante": _desplante(D_empotramiento),
    }
    agua = {"altura_m": altura_agua, "gamma_sat": gamma_sat,
            "E_agua_Tn_m": act["Eagua"], "E_suelo_bajo_agua_Tn_m": act["Esat"],
            "U_Tn_m": U, "brazo_U_m": 2.0 * L_base / 3.0, "M_U_Tn_m": M_U}
    return {"empuje": act, "pasivo": pas, "pesos": pes, "presiones": pres,
            "casos": casos, "agua": agua, "drenaje": DRENAJE_H65, "llave": llave, **chequeos,
            **_veredicto(chequeos)}


# ══════════════════════════════════════════════════════════════════════════════
# ACERO
# ══════════════════════════════════════════════════════════════════════════════

def barras_por_metro(As_cm2_m: float, s_max_cm: float = 30.0,
                     s_min_cm: float = 7.5, barras=BARRAS) -> dict:
    """Elige barra y separación para un As dado POR METRO de muro.

    En muros y zapatas el acero se especifica como 'Ø1/2" @ 0.20', no como un
    número de barras: la pieza es continua y lo que importa es el paso. Se
    prueba cada diámetro y se toma el de menor exceso cuya separación quepa
    entre s_min y s_max, redondeando el paso hacia abajo a múltiplos de 2.5 cm
    (que es como se replantea en obra).

    Con As infinito (`flexion.as_flexion`: el momento no cabe) no propone ninguna, y si
    la barra mayor al paso mínimo no alcanza, tampoco: `barra` queda vacía.
    """
    if As_cm2_m <= 0 or math.isinf(As_cm2_m):
        return {"texto": "—" if As_cm2_m <= 0 else "sección insuficiente",
                "barra": "", "s_cm": 0.0, "As_prov_cm2_m": 0.0}

    mejor = None
    for nombre, area in barras:
        s = 100.0 * area / As_cm2_m               # separación teórica
        s = math.floor(s / 2.5 + 1e-9) * 2.5      # a paso de obra
        if s < s_min_cm:
            continue                              # barra muy chica, se apiña
        s = min(s, s_max_cm)
        As_prov = 100.0 * area / s
        exceso = As_prov - As_cm2_m
        if mejor is None or exceso < mejor[0]:
            mejor = (exceso, nombre, s, As_prov)

    if mejor is None:                             # ni la mayor alcanza al paso mínimo
        return {"texto": "no cabe en una capa", "barra": "", "s_cm": 0.0,
                "As_prov_cm2_m": 0.0}

    _, nombre, s, As_prov = mejor
    num = NUM_BARRA.get(nombre)
    paso = f"{s/100:.3f}".removesuffix("0")       # 0.30, pero 0.225
    return {"texto": f"{nombre}" + (f" (#{num})" if num else "") + f" @ {paso} m",
            "barra": nombre, "s_cm": round(s, 1),
            "As_prov_cm2_m": round(As_prov, 2)}


def _as_flexion(Mu_Tnm_m: float, d_cm: float, fc: float, fy: float,
                b_cm: float = 100.0) -> float:
    """As [cm²/m] en una franja de 1 m. Wrapper fino sobre
    engine.flexion.as_flexion (fórmula ÚNICA del repo); acá cambia el orden de
    los argumentos porque en muro el ancho es siempre 1 m."""
    return flexion.as_flexion(Mu_Tnm_m, b_cm, d_cm, fc, fy)


def _vc(d_cm: float, fc: float, b_cm: float = 100.0) -> float:
    """Vc [Tn] en una franja de 1 m. Wrapper sobre engine.flexion."""
    return flexion.vc_unidireccional(b_cm, d_cm, fc)


def _chequeo_cuantia(As_cm2_m: float, d_cm: float, fc: float, fy: float) -> dict:
    """Cuantía contra la máxima de C.10.3.5 en una franja de 1 m. Wrapper sobre
    engine.flexion."""
    r = flexion.chequeo_cuantia(As_cm2_m, 100.0, d_cm, fc, fy)
    return {"rho": r["rho"], "rho_max": r["rho_c1035"],
            "seccion_suficiente": r["seccion_suficiente"],
            "As_max_cm2_m": r["As_max_cm2"]}


def _separacion_por_fisuracion(recubrimiento_cm: float, fy: float) -> float:
    """Separación máxima [cm] del refuerzo a flexión — C.10.6.4, con fs = 2/3·fy."""
    r = 280.0 * flexion.KGCM2_POR_MPA / (2.0 / 3.0 * fy)
    return min(38.0 * r - 2.5 * recubrimiento_cm, 30.0 * r)


def _rho_de_muro(fina: float, gruesa: float, barra: str, fy: float) -> float:
    """C.14.3.2 y C.14.3.3: la cuantía menor vale hasta la barra No. 5 y con fy de al
    menos 420 MPa."""
    return fina if NUM_BARRA.get(barra, 0) <= 5 and fy >= 4200.0 else gruesa


def _acero_de_franja(Mu: float, cortante, espesor: float, recubrimiento_cm: float,
                     fc: float, fy: float, as_minimo, s_max_cm: float = 30.0) -> dict:
    """Acero de una franja de 1 m: prueba cada barra con su d y, de las que cumplen, deja
    la que menos pone.

    El recubrimiento va hasta el borde de la barra (C.7.7.1), así que d descuenta
    también media barra, y el cortante que resiste cambia con ella.

    `cortante(d)` da Vu [Tn/m] y `as_minimo(As, d, barra)`, el mínimo de la pieza [cm²/m].
    """
    opciones = []
    for barra, area in BARRAS:
        d = espesor * 100.0 - recubrimiento_cm - DB_CM[barra] / 2.0
        As = _as_flexion(Mu, d, fc, fy)
        As_min = as_minimo(As, d, barra)
        As_req = max(As, As_min)
        ref = barras_por_metro(As_req, s_max_cm, barras=((barra, area),))
        cuantia = _chequeo_cuantia(ref["As_prov_cm2_m"] or As_req, d, fc, fy)
        if not ref["barra"]:
            cuantia["seccion_suficiente"] = False
        Vu, phiVc = cortante(d), PHI_CORTE * _vc(d, fc)
        opciones.append({"d_cm": d, "As_flexion_cm2_m": As, "As_min_cm2_m": As_min,
                         "As_req_cm2_m": As_req, "manda_minimo": As_min > As,
                         "refuerzo": ref, "cuantia": cuantia,
                         "Vu": Vu, "phiVc": phiVc, "corte_cumple": Vu <= phiVc})
    return min(opciones, key=lambda o: (
        not (o["cuantia"]["seccion_suficiente"] and o["corte_cumple"]),
        o["refuerzo"]["As_prov_cm2_m"] or math.inf))


def _incremento_sismico(H: float, gamma: float, phi_grados: float, kh: float,
                        kv: float, q: float, ka: float | None) -> tuple[float, float]:
    """Lo que Mononobe-Okabe suma al empuje activo, y su momento a 0.6·H. Sale de φ, así
    que no se puede sumar a un `ka` dado aparte."""
    if not kh:
        return 0.0, 0.0
    if ka is not None:
        raise ValueError("con sismo el empuje sale de φ (Mononobe-Okabe): no va con un ka dado")
    sis = empuje_sismico(H, gamma, phi_grados, kh, kv, q=q)
    if not sis["valido"]:
        raise ValueError(sis["motivo"])
    dP = sis["delta_Pae"] + sis["delta_Eq"]
    return dP, dP * sis["brazo_dinamico"]


def acero_pantalla(h_pantalla: float, t_pantalla: float, gamma_relleno: float,
                   phi_grados: float, fc: float, fy: float, q: float = 0.0,
                   ka: float | None = None, kh: float = 0.0, kv: float = 0.0,
                   gamma_concreto: float = GAMMA_CONCRETO,
                   hw_pantalla: float = 0.0, gamma_sat: float | None = None) -> dict:
    """Refuerzo vertical de la pantalla, en su arranque (sección crítica).

    La pantalla es un voladizo empotrado en la zapata: toma todo el momento del
    empuje que actúa sobre su altura libre. Tracción en la cara del relleno.

    El relleno, el agua y la sobrecarga siempre suman, así que mandan la C.9-1, la C.9-2 o, con
    sismo, la C.9-5: 1.6 del empuje (suelo y agua), 1.0 de la sobrecarga y 1.0 del sismo, que es
    el incremento de Mononobe-Okabe a 0.6 de la altura más la inercia de la pantalla.

    Args:
        hw_pantalla: nivel del agua sobre el ARRANQUE de la pantalla [m]: el de la base menos
                     el espesor de la zapata. Con sismo no se calcula (ValueError).
    """
    _sin_sismo_con_agua(kh, hw_pantalla)
    h = h_pantalla
    est = empuje_activo(h, gamma_relleno, phi_grados, q=q, ka=ka,
                        hw=hw_pantalla, gamma_sat=gamma_sat)
    dP, M_dP = _incremento_sismico(h, gamma_relleno, phi_grados, kh, kv, q, ka)
    F_i = kh * gamma_concreto * t_pantalla * h
    acciones = {}
    for nombre, _, L, E in COMBINACIONES:
        if E and not kh:
            continue
        acciones[nombre] = (
            FACTOR_H * (est["M_suelo"] + est["M_agua"]) + L * est["M_q"]
            + E * (M_dP + F_i * h / 2),
            FACTOR_H * (est["Ea"] + est["Eagua"]) + L * est["Eq"] + E * (dP + F_i))
    combinacion = max(acciones, key=lambda k: acciones[k][0])
    Mu = acciones[combinacion][0]
    Vu = max(V for _, V in acciones.values())

    def as_minimo(As: float, d: float, barra: str) -> float:
        # Voladizo: flexión de C.10 (C.14.1.2). El mínimo de C.10.5.1, o un tercio más
        # que el calculado (C.10.5.3); y en la junta, el vertical de muros (C.15.8.2.2)
        junta = _rho_de_muro(RHO_MIN_VERTICAL, 0.0015, barra, fy) * t_pantalla * 1e4
        return max(min(flexion.as_minimo(100.0, d, fc, fy), As * 4.0 / 3.0), junta)

    s_max = math.floor(min(30.0, _separacion_por_fisuracion(
        RECUBRIMIENTO_PANTALLA_CM, fy)) / 2.5) * 2.5
    acero = _acero_de_franja(Mu, lambda d: Vu, t_pantalla, RECUBRIMIENTO_PANTALLA_CM,
                             fc, fy, as_minimo, s_max)
    horizontal = _acero_de_franja(                       # C.14.3.3
        0.0, lambda d: 0.0, t_pantalla, RECUBRIMIENTO_PANTALLA_CM, fc, fy,
        lambda As, d, barra: _rho_de_muro(RHO_MIN_HORIZONTAL, 0.0025, barra, fy)
        * t_pantalla * 1e4)

    return {"Mu": Mu, "combinacion": combinacion, **acero,
            "As_horizontal_cm2_m": horizontal["As_req_cm2_m"],
            "refuerzo_horizontal": horizontal["refuerzo"]}


def reacciones_mayoradas(pesos: dict, t_zapata: float, L_base: float,
                         gamma_relleno: float, phi_grados: float, q: float = 0.0,
                         ka: float | None = None, kh: float = 0.0,
                         kv: float = 0.0, altura_agua: float = 0.0,
                         gamma_sat: float | None = None) -> list[dict]:
    """Presión del suelo bajo la zapata con cada combinación mayorada (C.15.2.1).

    No es la de servicio por un factor: el empuje se mayora más que el peso y la
    resultante se corre hacia la punta (comentario de C.15.2). El peso del relleno es H,
    como su empuje: va con 1.6 donde suma y con 0.9 donde alivia (C.9.2.7), y se prueban
    los dos. La sobrecarga puede no estar, quedar detrás del talón o cubrir todo el
    relleno; con sismo, no estar o cubrirlo todo, como en `verificar_sismo`.

    Con agua, la presión es la TOTAL (la que carga la zapata): la subpresión es parte de
    ella, y la losa recibe la misma distribución lineal. El agua entra en el empuje y en el
    peso del talón (saturado bajo el nivel), que vienen en `pesos`.

    Args:
        pesos: salida de `pesos_muro`, sin sobrecarga, con el mismo agua
        altura_agua, gamma_sat: el agua de `pesos` y su peso saturado (para el empuje)

    Returns:
        una por caso: `presiones_base` con las cargas mayoradas, más `combinacion`,
        `sobrecarga`, la carga total `W` y las que bajan sobre la zapata [Tn/m²]:
        `w_zapata` en todo el ancho y `w_talon` sobre el talón.
    """
    _sin_sismo_con_agua(kh, altura_agua)
    H = pesos["h_pantalla"] + t_zapata
    piezas = {d["pieza"]: d for d in pesos["detalle"]}
    L_talon = pesos["L_talon"]
    x_talon = L_base - L_talon / 2.0
    casos = []
    for nombre, D, L, E in COMBINACIONES:
        if E and not kh:
            continue
        lugares = [("sin sobrecarga", 0.0, 0.0)]
        if q > 0 and L:
            if not E:
                lugares.append(("detrás del talón", q, 0.0))
            lugares.append(("en todo el relleno", q, q))
        for lugar, q_empuja, q_pesa in lugares:
            est = empuje_activo(H, gamma_relleno, phi_grados, q=q_empuja, ka=ka,
                                hw=altura_agua, gamma_sat=gamma_sat)
            M_volc = FACTOR_H * (est["M_suelo"] + est["M_agua"]) + L * est["M_q"]
            if E:
                M_volc += E * _incremento_sismico(H, gamma_relleno, phi_grados, kh, kv,
                                                  q_empuja, ka)[1]
                M_volc += E * kh * (q_pesa * L_talon * H + sum(
                    piezas[p]["W"] * piezas[p]["altura"]
                    for p in ("zapata", "pantalla", "relleno")))
            sube = E * kv                    # la componente vertical alivia el peso
            for F_H in (FACTOR_H_ALIVIA, FACTOR_H):
                W_q = (L - sube) * q_pesa * L_talon
                W = W_q + sum((F - sube) * piezas[p]["W"] for p, F in (
                    ("zapata", D), ("pantalla", D), ("relleno", F_H)))
                M = W_q * x_talon + sum((F - sube) * piezas[p]["M"] for p, F in (
                    ("zapata", D), ("pantalla", D), ("relleno", F_H)))
                casos.append({
                    **presiones_base(W, M - M_volc, L_base), "W": W,
                    "combinacion": nombre, "sobrecarga": lugar,
                    "w_zapata": (D - sube) * piezas["zapata"]["W"] / L_base,
                    "w_talon": ((F_H - sube) * pesos["w_relleno_m2"]
                                + (L - sube) * q_pesa)})
    return casos


def _empuje_del_suelo(reaccion: dict, x0: float, x1: float,
                      cara: float) -> tuple[float, float]:
    """Fuerza de la presión entre x0 y x1, medidos desde la punta, y su momento en `cara`."""
    c0, c1 = reaccion["contacto"]
    if math.isinf(reaccion["sigma_max"]):        # la resultante se sale de la base
        return (math.inf, math.inf) if x0 <= c0 <= x1 else (0.0, 0.0)
    a, b = max(x0, c0), min(x1, c1)
    if b <= a:
        return 0.0, 0.0
    s0, s1 = reaccion["sigma_punta"], reaccion["sigma_talon"]
    Fa, Fb = ((s0 + (s1 - s0) * (x - c0) / (c1 - c0)) * (b - a) / 2.0 for x in (a, b))
    return Fa + Fb, (Fa * abs(cara - a - (b - a) / 3.0)
                     + Fb * abs(cara - b + (b - a) / 3.0))


def _as_minimo_zapata(t_zapata: float, fy: float):
    """C.10.5.4: en zapatas, el de retracción y temperatura (C.7.12.2.1)."""
    return lambda As, d, barra: flexion.cuantia_retraccion(fy) * t_zapata * 1e4


def acero_punta(a_punta: float, t_zapata: float, reacciones: list[dict],
                fc: float, fy: float) -> dict:
    """Refuerzo de la punta: voladizo que el suelo empuja hacia ARRIBA.

    La presión del suelo la flecta hacia arriba y el peso propio de la zapata la
    alivia; la tracción queda en la cara INFERIOR. El momento va en la cara de la
    pantalla (C.15.4.2) y el cortante a una distancia d (C.11.1.3.1).

    Args:
        reacciones: las de `reacciones_mayoradas`. Manda la peor, en momento y en cortante.
    """
    if a_punta <= 0:
        return {"aplica": False, "As_req_cm2_m": 0.0,
                "refuerzo": barras_por_metro(0.0), "corte_cumple": True}

    momentos = [_empuje_del_suelo(r, 0.0, a_punta, a_punta)[1]
                - r["w_zapata"] * a_punta ** 2 / 2.0 for r in reacciones]
    Mu = max(momentos)
    manda = reacciones[momentos.index(Mu)]

    def cortante(d: float) -> float:
        x = a_punta - d / 100.0
        return max(_empuje_del_suelo(r, 0.0, x, x)[0] - r["w_zapata"] * x
                   for r in reacciones) if x > 0 else 0.0

    return {"aplica": True, "Mu": Mu, "combinacion": manda["combinacion"],
            "sobrecarga": manda["sobrecarga"],
            **_acero_de_franja(max(Mu, 0.0), cortante, t_zapata, RECUBRIMIENTO_ZAPATA_CM,
                               fc, fy, _as_minimo_zapata(t_zapata, fy))}


def acero_talon(L_talon: float, t_zapata: float, L_base: float,
                reacciones: list[dict], fc: float, fy: float) -> dict:
    """Refuerzo del talón: voladizo cargado hacia ABAJO por el relleno.

    El relleno, la sobrecarga y el peso propio lo bajan, y la presión del suelo lo
    alivia; la tracción queda en la cara SUPERIOR. Si en alguna combinación la presión puede
    más, se dobla al revés y `inferior` trae el acero de abajo. Como cuelga de la pantalla, el
    cortante no se reduce a una distancia d (C.11.1.3(a)). Y el mayor cortante puede no estar en
    la cara: si la presión se junta contra la pantalla, está donde iguala a la carga.

    Args:
        reacciones: las de `reacciones_mayoradas`. Manda la peor, en momento y en cortante.
    """
    if L_talon <= 0:
        return {"aplica": False, "As_req_cm2_m": 0.0, "refuerzo": barras_por_metro(0.0),
                "corte_cumple": True, "inferior": {"aplica": False, "Mu": 0.0}}

    cara = L_base - L_talon
    momentos, cortantes = [], []
    for r in reacciones:
        w = r["w_zapata"] + r["w_talon"]
        momentos.append(w * L_talon ** 2 / 2.0
                        - _empuje_del_suelo(r, cara, L_base, cara)[1])
        secciones = [cara]
        (c0, c1), s0, s1 = r["contacto"], r["sigma_punta"], r["sigma_talon"]
        if c1 > c0 and (s0 - w) * (s1 - w) < 0:  # donde la presión iguala a la carga
            secciones.append(max(cara, c0 + (c1 - c0) * (s0 - w) / (s0 - s1)))
        cortantes += [abs(w * (L_base - x) - _empuje_del_suelo(r, x, L_base, x)[0])
                      for x in secciones]
    Mu, Vu = max(momentos), max(cortantes)
    manda = reacciones[momentos.index(Mu)]

    def cara_con(M: float, r: dict) -> dict:
        return {"aplica": True, "Mu": M, "combinacion": r["combinacion"],
                "sobrecarga": r["sobrecarga"],
                **_acero_de_franja(max(M, 0.0), lambda d: Vu, t_zapata, RECUBRIMIENTO_ZAPATA_CM,
                                   fc, fy, _as_minimo_zapata(t_zapata, fy))}

    menor = min(momentos)
    return {**cara_con(Mu, manda),
            "inferior": cara_con(-menor, reacciones[momentos.index(menor)]) if menor < 0
            else {"aplica": False, "Mu": 0.0}}


def disenar(resultado_verificar: dict, t_pantalla: float, a_punta: float,
            t_zapata: float, L_base: float, gamma_relleno: float,
            phi_grados: float, fc: float, fy: float, q: float = 0.0,
            ka: float | None = None, kh: float = 0.0, kv: float = 0.0) -> dict:
    """Acero de las tres piezas, a partir del chequeo de estabilidad.

    Recibe el resultado de `verificar` en vez de recalcular: así es imposible
    diseñar el acero de un muro que no pasó estabilidad sin enterarse — el
    veredicto viaja en la respuesta. El agua (su nivel y su γsat) se toma de ese mismo
    resultado, en `agua`, para que no pueda haber dos versiones distintas.

    Con `kh` (y `kv`), los mismos de `verificar_sismo`, entran las combinaciones con
    sismo. Sin ellos el acero es solo el de las cargas permanentes y la sobrecarga.
    """
    agua = resultado_verificar["agua"]
    mo = kae_mononobe_okabe(phi_grados, kh, kv)
    if not mo["valido"]:
        return {"valido": False, "motivo": mo["motivo"]}
    pes = resultado_verificar["pesos"]
    gamma_concreto = (next(d["W"] for d in pes["detalle"] if d["pieza"] == "zapata")
                      / (L_base * t_zapata))

    pantalla = acero_pantalla(pes["h_pantalla"], t_pantalla, gamma_relleno,
                              phi_grados, fc, fy, q=q, ka=ka, kh=kh, kv=kv,
                              gamma_concreto=gamma_concreto,
                              hw_pantalla=max(agua["altura_m"] - t_zapata, 0.0),
                              gamma_sat=agua["gamma_sat"])
    reacciones = reacciones_mayoradas(pes, t_zapata, L_base, gamma_relleno,
                                      phi_grados, q=q, ka=ka, kh=kh, kv=kv,
                                      altura_agua=agua["altura_m"],
                                      gamma_sat=agua["gamma_sat"])
    punta = acero_punta(a_punta, t_zapata, reacciones, fc, fy)
    talon = acero_talon(pes["L_talon"], t_zapata, L_base, reacciones, fc, fy)

    return {"valido": True, "kh": kh, "kv": kv,
            "pantalla": pantalla, "punta": punta, "talon": talon,
            "estabilidad_cumple": resultado_verificar["cumple_todo"],
            "corte_cumple_todo": all(
                p.get("corte_cumple", True) for p in (pantalla, punta, talon)),
            "secciones_suficientes": all(
                p.get("cuantia", {}).get("seccion_suficiente", True)
                for p in (pantalla, punta, talon, talon["inferior"]))}


# ══════════════════════════════════════════════════════════════════════════════
# LLAVE DE CORTANTE
# ══════════════════════════════════════════════════════════════════════════════

def llave_cortante(d_llave: float, D_empotramiento: float, gamma: float,
                   phi_grados: float, c: float = 0.0,
                   kp: float | None = None) -> dict:
    """Resistencia adicional al deslizamiento que aporta una llave bajo la zapata.

    Cuando la fricción base-suelo no alcanza, se baja un diente de concreto que
    obliga a la falla a cortar el SUELO en vez de deslizar por la interfaz. Lo
    que aporta es el empuje pasivo del bloque que queda delante, entre la cota
    de la punta y el fondo de la llave:

        ΔEp = Ep(D + d_llave) − Ep(D)

    Se resta el pasivo que ya existía a la cota de la punta porque ese no es
    nuevo: si ya se estaba contando, contarlo otra vez es duplicarlo.

    La llave empuja contra el suelo de CIMENTACIÓN: `gamma`, `phi_grados` y `c` son los
    de ese estrato, no los del relleno.

    Args:
        d_llave:          altura de la llave por debajo del fondo de zapata [m]
        D_empotramiento:  profundidad de la punta bajo el terreno [m]. Con 0 no cuenta el
                          peso del suelo de enfrente, que se puede excavar después
        c:                cohesión del suelo delante de la llave [Tn/m²]
        kp:               coeficiente explícito (el Kpe del sismo); si no, Rankine
    """
    if d_llave <= 0:
        return {"aplica": False, "delta_Ep": 0.0, "d_llave": 0.0}
    if D_empotramiento < 0:
        raise ValueError("D no puede ser negativo")

    prof_total = D_empotramiento + d_llave
    ep_con = empuje_pasivo(prof_total, gamma, phi_grados, c, kp)
    ep_sin = empuje_pasivo(D_empotramiento, gamma, phi_grados, c, kp)
    delta = ep_con["Ep"] - ep_sin["Ep"]

    return {"aplica": True, "d_llave": d_llave, "kp": ep_con["kp"],
            "Ep_con_llave": ep_con["Ep"], "Ep_sin_llave": ep_sin["Ep"],
            "delta_Ep": delta,
            "brazo": prof_total / 3.0}


# ══════════════════════════════════════════════════════════════════════════════
# SISMO — MONONOBE-OKABE
# ══════════════════════════════════════════════════════════════════════════════

# Condición seudoestática (tabla H.6.9-1)
FS_VOLCAMIENTO_SISMO_MIN = 2.0
FS_DESLIZAMIENTO_SISMO_MIN = 1.05
E_B_MAX_SISMO = 1.0 / 4.0

# kh / a_máx mínimo según el análisis de amplificación del sitio (tabla H.5.2-1)
RELACION_KH_AMAX = {
    "ninguno": 0.80,            # suelos, enrocados y roca muy fracturada (RQD < 50 %)
    "ninguno, en roca": 1.00,   # macizos rocosos (RQD > 50 %)
    "unidimensional": 0.67,
    "bidimensional": 0.50,
}


def coeficiente_sismico(Aa: float, Fa: float, I: float = 1.0,
                        amplificacion: str = "ninguno") -> float:
    """kh mínimo del análisis seudoestático (H.6.8, que manda a H.5.2.5).

        kh = relación · a_máx,  con  a_máx = Aa·Fa·I  (el espectro de A.2.6 en T = 0)

    La relación sale de la tabla H.5.2-1 y nunca pasa de 1. Con microzonificación, a_máx
    es la de su espectro.
    """
    if amplificacion not in RELACION_KH_AMAX:
        raise ValueError(f"amplificacion debe ser una de {list(RELACION_KH_AMAX)}")
    return RELACION_KH_AMAX[amplificacion] * Aa * Fa * I


def kae_mononobe_okabe(phi_grados: float, kh: float, kv: float = 0.0,
                       delta_grados: float = 0.0, beta_grados: float = 0.0,
                       i_grados: float = 0.0) -> dict:
    """Coeficiente de empuje activo SÍSMICO (Mononobe-Okabe).

        θ = arctan( kh / (1 − kv) )

                          cos²(φ − θ − β)
        Kae = ───────────────────────────────────────────────────────
              cosθ·cos²β·cos(δ+β+θ)·[1 + √(R)]²

              R = sin(φ+δ)·sin(φ−θ−i) / (cos(δ+β+θ)·cos(i−β))

    Con kh = 0 se reduce EXACTAMENTE a Ka de Rankine cuando δ = β = i = 0, que
    es la comprobación que fija el test: si alguien toca esta fórmula y esa
    identidad se rompe, el error salta solo.

    Si φ − θ − i < 0 no hay solución real: el sismo pedido supera lo que el
    talud puede sostener y hay que replantear la geometría, no seguir
    calculando. Se devuelve `valido: False` en vez de un número sin sentido.

    Args:
        kh: coeficiente sísmico horizontal; el mínimo sale de `coeficiente_sismico`
        kv: coeficiente sísmico vertical, positivo hacia arriba
        delta_grados: fricción muro-relleno
        beta_grados:  inclinación del respaldo respecto de la vertical
        i_grados:     inclinación del relleno
    """
    if not 0 < phi_grados < 90:
        raise ValueError(f"φ fuera de rango: {phi_grados}")
    if kv >= 1.0:
        raise ValueError("kv >= 1 no tiene sentido físico")

    _revisar_kh(kh, kv)
    theta = math.atan(kh / (1.0 - kv))
    phi = math.radians(phi_grados)
    delta = math.radians(delta_grados)
    beta = math.radians(beta_grados)
    i = math.radians(i_grados)

    if phi - theta - i < 0:
        return {"valido": False, "theta_grados": math.degrees(theta),
                "kae": None,
                "motivo": ("φ − θ − i < 0: el sismo supera la capacidad del "
                           "talud. Hay que bajar kh o cambiar la geometría.")}

    num = math.cos(phi - theta - beta) ** 2
    den_cos = math.cos(delta + beta + theta)
    R = (math.sin(phi + delta) * math.sin(phi - theta - i)) / \
        (den_cos * math.cos(i - beta))
    den = (math.cos(theta) * math.cos(beta) ** 2 * den_cos
           * (1.0 + math.sqrt(R)) ** 2)

    return {"valido": True, "kae": num / den, "theta_grados": math.degrees(theta),
            "kh": kh, "kv": kv}


def kpe_mononobe_okabe(phi_grados: float, kh: float, kv: float = 0.0) -> dict:
    """Coeficiente de empuje PASIVO con sismo, muro vertical y liso, terreno horizontal.

        Kpe = cos²(φ − θ) / (cos²θ · [1 − √(senφ·sen(φ − θ)/cosθ)]²)

    La inercia ayuda a la cuña a salir, así que Kpe < Kp; con kh = 0 es el Kp de Rankine.
    Si φ < θ no hay solución y se devuelve `valido: False`.
    """
    if not 0 < phi_grados < 90:
        raise ValueError(f"φ fuera de rango: {phi_grados}")
    if kv >= 1.0:
        raise ValueError("kv >= 1 no tiene sentido físico")

    _revisar_kh(kh, kv)
    theta = math.atan(kh / (1.0 - kv))
    phi = math.radians(phi_grados)
    if phi < theta:
        return {"valido": False, "kpe": None, "theta_grados": math.degrees(theta),
                "motivo": "φ < θ: con ese sismo el suelo no da empuje pasivo."}
    raiz = math.sqrt(math.sin(phi) * math.sin(phi - theta) / math.cos(theta))
    kpe = math.cos(phi - theta) ** 2 / (math.cos(theta) * (1.0 - raiz)) ** 2
    return {"valido": True, "kpe": kpe, "theta_grados": math.degrees(theta)}


def empuje_sismico(H: float, gamma: float, phi_grados: float, kh: float,
                   kv: float = 0.0, delta_grados: float = 0.0,
                   beta_grados: float = 0.0, i_grados: float = 0.0,
                   q: float = 0.0) -> dict:
    """Empuje total sísmico y su incremento dinámico, con puntos de aplicación.

        Pae  = ½·Kae·γ·H²·(1 − kv)   total (estático + dinámico)
        Pa   = ½·Ka ·γ·H²            estático, actúa a H/3
        ΔPae = Pae − Pa              incremento dinámico, actúa a 0.6H

    La sobrecarga `q` empuja igual, con brazo estático H/2: Eq = Ka·q·H y
    ΔEq = Kae·q·H·(1 − kv) − Eq. `E` es la suma de todo.

    Lo del 0.6H es Seed-Whitman: el incremento dinámico NO se reparte como el
    estático, se concentra arriba. Poner todo a H/3 subestima el momento de
    volcamiento, que es justo lo que el sismo empeora.
    """
    mo = kae_mononobe_okabe(phi_grados, kh, kv, delta_grados, beta_grados,
                            i_grados)
    if not mo["valido"]:
        return {"valido": False, "motivo": mo["motivo"],
                "theta_grados": mo["theta_grados"]}

    # La parte estática, con la misma fricción y el mismo talud que la sísmica
    ka = kae_mononobe_okabe(phi_grados, 0.0, 0.0, delta_grados, beta_grados,
                            i_grados)["kae"]
    Pa = 0.5 * ka * gamma * H * H
    Pae = 0.5 * mo["kae"] * gamma * H * H * (1.0 - kv)
    dPae = Pae - Pa
    Eq = ka * q * H
    dEq = mo["kae"] * q * H * (1.0 - kv) - Eq

    M = Pa * (H / 3.0) + Eq * (H / 2.0) + (dPae + dEq) * (0.6 * H)

    return {"valido": True, "kh": kh, "kv": kv, "kae": mo["kae"], "ka": ka,
            "theta_grados": mo["theta_grados"],
            "Pa": Pa, "Pae": Pae, "delta_Pae": dPae, "Eq": Eq, "delta_Eq": dEq,
            "E": Pae + Eq + dEq,
            "brazo_estatico": H / 3.0, "brazo_dinamico": 0.6 * H,
            "M_volcador": M}


def verificar_sismo(H: float, t_zapata: float, L_base: float, a_punta: float,
                    t_pantalla: float, gamma_relleno: float, phi_grados: float,
                    sigma_adm: float, mu_friccion: float, kh: float,
                    kv: float = 0.0, q: float = 0.0,
                    d_llave: float = 0.0, D_empotramiento: float = 0.0,
                    cohesion: float = 0.0,
                    gamma_concreto: float = GAMMA_CONCRETO,
                    phi_cimentacion: float | None = None,
                    gamma_cimentacion: float | None = None,
                    altura_agua: float = 0.0,
                    gamma_sat: float | None = None) -> dict:
    """Estabilidad del muro con sismo, análisis seudoestático (H.6.8).

    Con agua detrás no se calcula: Mononobe-Okabe no incluye el empuje hidrodinámico, y
    `altura_agua` > 0 da ValueError. El agua se revisa en `verificar`, sin sismo.

    Actúan el empuje de Mononobe-Okabe y la inercia `kh·W` del muro, del relleno sobre
    el talón y de la sobrecarga, cada una en su centroide. La sobrecarga puede no estar
    o estar completa —empuja, pesa y tiene inercia— y cada chequeo sale con la peor.

    Los mínimos bajan respecto del caso estático (2.00, 1.05 y e/B ≤ 1/4 en la tabla
    H.6.9-1) porque el sismo es una condición transitoria. La capacidad portante también
    puede subir por la misma razón (la tabla H.4.7-1 pasa de 3.0 a 1.5): eso va en el
    `sigma_adm` que da el llamador, no escondido acá.

    Args:
        kh, kv:           coeficientes sísmicos; el mínimo de kh, en `coeficiente_sismico`.
                          kv es positivo hacia arriba
        d_llave:          altura de la llave bajo la zapata [m]. Pide `phi_cimentacion` y
                          `gamma_cimentacion`, del suelo contra el que empuja
        cohesion:         la del suelo de cimentación, para la llave [Tn/m²]
        D_empotramiento:  profundidad de la base bajo el terreno del frente [m]. Es para
                          el desplante de H.6.7(a); en la llave no cuenta
    """
    if altura_agua:
        raise ValueError("con sismo no hay empuje del agua (Mononobe-Okabe no lo incluye): "
                         "no se calcula con altura_agua > 0")
    kpe = None
    _exigir_cimentacion(d_llave, phi_cimentacion, gamma_cimentacion, sigma_adm=sigma_adm,
                        mu_friccion=mu_friccion, D_empotramiento=D_empotramiento,
                        cohesion=cohesion, q=q)
    if d_llave > 0:
        pasivo = kpe_mononobe_okabe(phi_cimentacion, kh, kv)
        kpe = pasivo["kpe"]
    llave = llave_cortante(d_llave if kpe else 0.0, 0.0,
                           (gamma_cimentacion or 0.0) * (1.0 - kv),
                           phi_cimentacion, cohesion, kp=kpe)
    if d_llave > 0 and not kpe:
        llave["motivo"] = pasivo["motivo"]

    posiciones = {"sin sobrecarga": 0.0}
    if q > 0:
        posiciones["en todo el relleno"] = q
    casos = {}
    for nombre, q_caso in posiciones.items():
        sis = empuje_sismico(H, gamma_relleno, phi_grados, kh, kv, q=q_caso)
        if not sis["valido"]:
            return {"valido": False, "motivo": sis["motivo"]}
        pes = pesos_muro(H, t_zapata, L_base, a_punta, t_pantalla, gamma_relleno,
                         gamma_concreto, q=q_caso)
        # La componente vertical del sismo alivia el peso, no la inercia horizontal
        W = pes["W"] * (1.0 - kv)
        M_est = pes["M_estabilizador"] * (1.0 - kv)
        inercia = {"F": kh * pes["W"],
                   "M": kh * sum(d["W"] * d["altura"] for d in pes["detalle"])}
        M_volc = sis["M_volcador"] + inercia["M"]
        F_act = sis["E"] + inercia["F"]
        F_res = W * mu_friccion + llave["delta_Ep"]
        casos[nombre] = {**presiones_base(W, M_est - M_volc, L_base),
                         "sismo": sis, "pesos": pes, "inercia": inercia,
                         "M_estabilizador": M_est, "M_volcador": M_volc,
                         "F_resistente": F_res, "F_actuante": F_act,
                         "FS_volcamiento": M_est / M_volc,
                         "FS_deslizamiento": F_res / F_act}

    pres, exc = _peor_caso(casos, L_base, E_B_MAX_SISMO)
    vol, des = (min(casos, key=lambda k: casos[k][fs])
                for fs in ("FS_volcamiento", "FS_deslizamiento"))
    fs_vol, fs_desl = casos[vol]["FS_volcamiento"], casos[des]["FS_deslizamiento"]
    chequeos = {
        "volcamiento": {"FS": fs_vol, "minimo": FS_VOLCAMIENTO_SISMO_MIN,
                        "cumple": fs_vol >= FS_VOLCAMIENTO_SISMO_MIN,
                        "sobrecarga": vol},
        "deslizamiento": {"FS": fs_desl, "minimo": FS_DESLIZAMIENTO_SISMO_MIN,
                          "cumple": fs_desl >= FS_DESLIZAMIENTO_SISMO_MIN,
                          "aporte_llave": llave["delta_Ep"], "sobrecarga": des},
        "excentricidad": exc,
        "capacidad_portante": {"sigma_max": pres["sigma_max"],
                               "sigma_adm": sigma_adm,
                               "cumple": pres["sigma_max"] <= sigma_adm},
        "desplante": _desplante(D_empotramiento),
    }
    return {"valido": True, "sismo": casos[vol]["sismo"], "llave": llave,
            "pesos": casos[vol]["pesos"], "presiones": pres, "casos": casos, **chequeos,
            **_veredicto(chequeos)}


# ══════════════════════════════════════════════════════════════════════════════
# ESTABILIDAD GLOBAL DEL CONJUNTO
# ══════════════════════════════════════════════════════════════════════════════

def sobrecarga_equivalente(H: float, t_zapata: float, L_base: float,
                           a_punta: float, t_pantalla: float,
                           gamma_relleno: float,
                           gamma_concreto: float = GAMMA_CONCRETO,
                           q: float = 0.0) -> dict:
    """Presión que el muro transmite al terreno, para el análisis de talud.

    LA TRAMPA: `pesos_muro` incluye el relleno sobre el talón porque para
    volcamiento ESE relleno estabiliza. Pero en el análisis global el terreno
    ya está modelado con su perfil y sus estratos — ese mismo suelo ya pesa
    ahí. Meterlo otra vez como sobrecarga lo cuenta DOS VECES y da un FS más
    bajo que el real, o sea un muro sobre-dimensionado sin motivo.

    Por eso acá solo entra el CONCRETO (zapata + pantalla) y la sobrecarga
    externa `q` si la hay. El suelo lo pone el perfil.

    Devuelve la presión media sobre el ancho de la base, en Tn/m².
    """
    pes = pesos_muro(H, t_zapata, L_base, a_punta, t_pantalla, gamma_relleno,
                     gamma_concreto, q=0.0)
    concreto = sum(d["W"] for d in pes["detalle"]
                   if d["pieza"] in ("zapata", "pantalla"))
    relleno = sum(d["W"] for d in pes["detalle"] if d["pieza"] == "relleno")

    q_externa = q * pes["L_talon"] if q > 0 else 0.0
    presion = (concreto + q_externa) / L_base

    return {"W_concreto": concreto, "W_relleno_excluido": relleno,
            "q_externa": q_externa, "presion": presion, "L_base": L_base}


def verificar_estabilidad_global(H: float, t_zapata: float, L_base: float,
                                 a_punta: float, t_pantalla: float,
                                 gamma_relleno: float,
                                 perfil: list[tuple[float, float]],
                                 estratos: list[dict],
                                 x_muro: float,
                                 x_centros: tuple[float, float, int],
                                 y_centros: tuple[float, float, int],
                                 radios: tuple[float, float, int],
                                 q: float = 0.0,
                                 nivel_freatico: float | None = None,
                                 gamma_concreto: float = GAMMA_CONCRETO,
                                 metodo: str = "bishop", kh: float = 0.0) -> dict:
    """Falla profunda del conjunto muro + talud.

    Es el cuarto modo de falla, y el único que los otros tres no ven: la
    superficie pasa POR DEBAJO de la zapata sin cortarla, y el muro se va
    entero con el talud aunque cumpla volcamiento, deslizamiento y capacidad
    portante.

    El muro entra como sobrecarga sobre el terreno — ver `sobrecarga_equivalente`
    y su advertencia sobre el doble conteo del relleno.

    Args:
        x_muro:   abscisa del borde izquierdo de la zapata sobre el perfil [m]: la PUNTA, si
                  el terreno baja hacia la izquierda. Las superficies que salen por debajo
                  de la zapata no cuentan: el muro las tapa.
        kh:       coeficiente sísmico del talud (H.5.2.5); con kh > 0 el mínimo es 1.05
        perfil, estratos, x_centros, y_centros, radios: ver estabilidad_global
    """
    sc = sobrecarga_equivalente(H, t_zapata, L_base, a_punta, t_pantalla,
                                gamma_relleno, gamma_concreto, q=q)

    r = estabilidad_global.buscar_circulo_critico(
        perfil, estratos, x_centros, y_centros, radios, metodo,
        nivel_freatico,
        sobrecargas=[{"x_ini": x_muro, "x_fin": x_muro + L_base,
                      "q": sc["presion"]}], kh=kh, no_cortar=(x_muro, x_muro + L_base))

    if not r["valido"]:
        return {"valido": False, "motivo": r["motivo"], "sobrecarga": sc}

    return {**r, "sobrecarga": sc, "kh": kh}
