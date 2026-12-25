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
      Ojo: α = 1 es OPTIMISTA y no es lo que pide la NSR-10. Por defecto este módulo
      usa el α de H.4.7.2(c), que baja con la resistencia de la arcilla; para repetir
      esa hoja hay que pedirle α = 1.

    · PILOTES HINCADOS — verificado solo PARCIALMENTE:
        estrato 2:  fs = αu·su = 0.30·80.598831 = 24.179649  ✓ exacto
        estrato 1:  αu·su = 13.154425 pero la hoja pone 8.164615  ✗
      No se pudo reproducir el estrato 1 con β·σ'v, K·σ'v·tan(δ) ni su desde
      c-φ. Puede ser un tope de fs, un cambio de método, o un error de la hoja.
      NO se usa como referencia.

UNIDADES (las de obra): longitudes en m, cargas en Tn, cohesión y presiones en
Tn/m², peso específico en Tn/m³.

CARGAS: la capacidad del pilote se revisa con las de SERVICIO (C.15.2.2) y el
concreto del cabezal con las MAYORADAS (C.15.2.1).

Módulo PURO.
"""
from __future__ import annotations

import math

from engine import flexion

GAMMA_CONCRETO = 2.4          # Tn/m³
from engine.flexion import PHI_CORTE    # fuente única
from engine.zapatas import _anclaje, _entra, _union, _vp_con_momento      # las de las zapatas

FS_FRICCION = 2.0             # usual; el mínimo de H.4.7.2 es el de la tabla H.2.4-1 (1.5)
FS_PUNTA = 3.0                # tabla H.4.7-1, carga muerta + viva normal

PA = 101.325 / 9.80665        # Tn/m², presión atmosférica
INTERFAZ = 2.0 / 3.0          # H.4.7.2(b): τL = 2/3·τF si no hay ensayos de la obra

# Separación mínima entre ejes de pilotes, en diámetros. Menos que esto y los
# bulbos de presión se solapan tanto que el grupo trabaja como un bloque.
SEP_MIN_DIAMETROS = 2.5


# ══════════════════════════════════════════════════════════════════════════════
# CAPACIDAD DE UN PILOTE
# ══════════════════════════════════════════════════════════════════════════════

def alfa_nsr(su: float) -> float:
    """Adherencia α de una arcilla con resistencia no drenada `su` [Tn/m²] — H.4.7.2(c):

        α = 0.2 + 0.8·exp(0.35 − 2·su/PA) ≤ 1.0
    """
    return min(1.0, 0.2 + 0.8 * math.exp(0.35 - 2.0 * su / PA))


def friccion_alfa(estratos: list[dict], D: float, alfa: float | None = None) -> dict:
    """Fricción lateral en suelo cohesivo por el método α.

        fs = α · su          en cada estrato
        Qs = π · D · Σ(fs · ΔL)

    Args:
        estratos: lista de {"su": Tn/m², "espesor": m} de arriba hacia abajo.
                  Se admite "c" como alias de "su" (las hojas usan las dos).
        D:        diámetro del pilote [m]
        alfa:     factor de adherencia. None = el de la norma en cada estrato
                  (`alfa_nsr`); 1.0 reproduce la hoja CHH BARCELONA.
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
        a = alfa_nsr(su) if alfa is None else alfa
        fs = a * su
        suma_fs_dl += fs * dl
        detalle.append({"su": su, "alfa": a, "metodo": f"α={a:.3f}", "espesor": dl, "fs": fs,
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
                     alfa: float | None = None, fs_friccion: float = FS_FRICCION,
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
            "separacion_suficiente": m * n == 1 or razon >= SEP_MIN_DIAMETROS}


# ══════════════════════════════════════════════════════════════════════════════
# CABEZAL
# ══════════════════════════════════════════════════════════════════════════════

def reparto_cargas(P: float, Mx: float, My: float,
                   posiciones: list[tuple[float, float]]) -> dict:
    """Carga en cada pilote suponiendo cabezal RÍGIDO.

        Qi = P/n + Mx·yi/Σy² + My·xi/Σx²

    Las posiciones van respecto del punto donde cae la carga. Si no es el centroide
    de los pilotes, o la planta no es simétrica, se usa la fórmula completa, con la
    excentricidad y Σxy.

    Con todos los pilotes en una línea, el momento que la hace girar no lo toma
    nadie: ValueError. Si alguna carga sale negativa el pilote está traccionado: no
    es necesariamente un error, pero hay que diseñarlo para eso y se marca.
    """
    n = len(posiciones)
    if n == 0:
        raise ValueError("hace falta al menos un pilote")

    xc = sum(x for x, _ in posiciones) / n
    yc = sum(y for _, y in posiciones) / n
    respecto = [(x - xc, y - yc) for x, y in posiciones]
    mx, my = Mx - P * yc, My - P * xc                 # en el centroide
    sum_x2 = sum(x * x for x, _ in respecto)
    sum_y2 = sum(y * y for _, y in respecto)
    sum_xy = sum(x * y for x, y in respecto)
    total, det = sum_x2 + sum_y2, sum_x2 * sum_y2 - sum_xy ** 2
    if det > 1e-9 * total ** 2:
        gx = (my * sum_y2 - mx * sum_xy) / det        # cuánto sube la carga por metro
        gy = (mx * sum_x2 - my * sum_xy) / det
    else:                                             # en una línea, o uno solo
        ux = math.sqrt(sum_x2 / total) if total else 0.0
        uy = math.copysign(math.sqrt(sum_y2 / total), sum_xy) if total else 0.0
        a_lo_largo = my * ux + mx * uy
        suelto = math.hypot(my - a_lo_largo * ux, mx - a_lo_largo * uy)
        if suelto > 1e-9 * (abs(P) * (1.0 + math.sqrt(total)) + abs(Mx) + abs(My)):
            raise ValueError(f"Hay un momento de {suelto:.2f} Tn·m que ningún pilote toma: están "
                             "todos en una línea. Agregá otra fila o pasalo a una viga de amarre.")
        gx, gy = (a_lo_largo * u / total if total else 0.0 for u in (ux, uy))

    cargas = [P / n + gx * x + gy * y for x, y in respecto]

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


# Distancia mínima del BORDE del pilote al borde del cabezal. Es lo que hace
# falta para anclar el acero y para absorber el desvío de hincado, que en obra
# nunca es cero.
BORDE_LIBRE_MIN = 0.15          # m
RECUBRIMIENTO = 0.075           # m, contra suelo
DB_PARRILLA = 2.54              # cm, una #8: con barras más delgadas d es algo mayor
D_MIN_CABEZAL = 0.30            # m sobre el refuerzo de abajo — C.15.7
FACTOR_MAYORADO = 1.6           # cubre 1.4D y 1.2D + 1.6L con cualquier mezcla (C.9.2.1)


def _d_cabezal(h: float, recubrimiento: float, db_cm: float) -> float:
    """Peralte [m] de la capa de ARRIBA de la parrilla, el menor de los dos."""
    d = h - recubrimiento - 1.5 * db_cm / 100.0
    if d <= 0:
        raise ValueError("el recubrimiento se come todo el canto")
    return d


def _afuera(distancia: float, D: float) -> float:
    """Parte de la reacción de un pilote que hace cortante en una sección (C.15.5.4):
    toda con el centro D/2 o más hacia afuera, nada D/2 o más hacia adentro y, en el
    medio, en línea recta. `distancia` es positiva hacia afuera."""
    return min(1.0, max(0.0, distancia / D + 0.5))


def capacidad_concreto_pilote(Q: float, Qu: float, D: float, fc: float,
                              con_sismo: bool = False) -> dict:
    """Límite del concreto del pilote — C.15.11.3, ecuaciones C.15-2 a C.15-5.

        servicio:  Q ≤ 0.25·f'c·Ag     (0.33 si `Q` incluye el sismo)
        mayorada:  Qu ≤ 0.35·f'c·Ag
    """
    if D <= 0 or fc <= 0:
        raise ValueError("D y f'c deben ser > 0")
    Ag = math.pi * (D * 100.0) ** 2 / 4.0                       # cm²
    limite = (0.33 if con_sismo else 0.25) * fc * Ag / 1000.0
    limite_u = 0.35 * fc * Ag / 1000.0
    return {"Ag_cm2": Ag, "fc": fc, "Q": Q, "Q_limite": limite, "Qu": Qu,
            "Qu_limite": limite_u, "cumple": Q <= limite and Qu <= limite_u}


def punzonamiento_cabezal(Q_max: float, D: float, h_cabezal: float,
                          fc: float, recubrimiento: float = RECUBRIMIENTO,
                          borde_x: float | None = None,
                          borde_y: float | None = None,
                          db_cm: float = DB_PARRILLA, ancho: float | None = None) -> dict:
    """Punzonamiento de UN pilote contra el cabezal, con `Q_max` mayorada.

    El perímetro crítico va a d/2 del pilote y es el que dé menos resistencia
    (C.11.11.1.2): el círculo completo, o abierto hacia los bordes vecinos.

        interior  π(D + d)                 αs = 40
        borde     π(D + d)/2 + 2·borde     αs = 30
        esquina   π(D + d)/4 + los dos     αs = 20
        de lado a lado    `ancho`          αs = 20

    `borde_x`, `borde_y`: del centro del pilote al borde del cabezal que tiene al
    lado en cada dirección [m]; None = lejos. `ancho`: lo que mide el cabezal de lado a
    lado si lleva una sola fila [m]; ahí los dos costados están cerca y al pilote lo separa
    una línea recta. Es el chequeo que decide el espesor del cabezal: si no cumple,
    engrosar, no sirve poner más acero.
    """
    d = _d_cabezal(h_cabezal, recubrimiento, db_cm)
    giro = math.pi * (D + d)
    opciones = [("interior", giro)]
    opciones += [("borde", giro / 2 + 2 * b) for b in (borde_x, borde_y) if b is not None]
    if borde_x is not None and borde_y is not None:
        opciones.append(("esquina", giro / 4 + borde_x + borde_y))
    if ancho is not None:
        opciones.append(("de lado a lado", ancho))
    Vc, bo, lugar = min((flexion.vc_punzonamiento(bo * 100.0, d * 100.0, fc,
                                                  alfa_s=flexion.ALFA_S.get(lugar, 20)), bo, lugar)
                        for lugar, bo in opciones)
    phiVc = PHI_CORTE * Vc
    return {"aplica": True, "d": d, "bo": bo, "lugar": lugar, "Vc": Vc, "phiVc": phiVc,
            "coef": Vc / (math.sqrt(fc) * bo * d * 10.0),
            "Vu": Q_max, "cumple": Q_max <= phiVc, "aprovechamiento": Q_max / phiVc}


def punzonamiento_columna(P: float, c_columna: float, h_cabezal: float,
                          fc: float, posiciones: list, cargas: list,
                          recubrimiento: float = RECUBRIMIENTO, *, D: float,
                          Mx: float = 0.0, My: float = 0.0,
                          cabezal: tuple[float, float] | None = None,
                          db_cm: float = DB_PARRILLA) -> dict:
    """Punzonamiento de la COLUMNA contra el cabezal — C.11.11. Cargas mayoradas.

        bo = 4(c + d)        perímetro crítico a d/2 de la cara de la columna
        Vu = P − Σ(reacciones de los pilotes DENTRO del perímetro)

    Al Vu se le suma lo que baja como cortante el momento de la columna, `Mx` y `My`
    (C.11.11.7), igual que en las zapatas.

    Este chequeo faltaba. `verificar_cabezal` verificaba el punzonamiento del
    PILOTE contra el cabezal y decía «chequeo completo», pero el modo en que la
    columna atraviesa el cabezal —el mismo de una zapata— no se miraba. En un
    cabezal de pocos pilotes bien separados suele ser el que GOBIERNA el
    espesor, porque casi toda la carga queda fuera del perímetro crítico.

    Un pilote a caballo del perímetro cuenta en parte (C.15.5.4.3). Descontarlo
    entero porque su centro cae adentro no es del lado seguro.

    `cabezal` = (Bx, By): si el perímetro no entra, no aplica y manda el corte de
    lado a lado (`cortante_una_direccion`).
    """
    if c_columna <= 0:
        return {"aplica": False, "motivo": "no se dio el lado de la columna"}
    d = _d_cabezal(h_cabezal, recubrimiento, db_cm)
    lado = c_columna + d                       # lado del perímetro crítico (m)
    if cabezal and lado > min(cabezal):
        return {"aplica": False, "d": d, "lado_critico": lado,
                "motivo": f"el perímetro ({lado:.2f} m de lado) se sale del cabezal: "
                          "manda el cortante de lado a lado"}
    dentro = 0.0
    for (x, y), q in zip(posiciones, cargas):
        dx, dy = abs(x) - lado / 2.0, abs(y) - lado / 2.0
        a_la_seccion = math.hypot(dx, dy) if dx > 0 and dy > 0 else max(dx, dy)
        dentro += q * (1.0 - _afuera(a_la_seccion, D))
    Vu = _vp_con_momento(max(P - dentro, 0.0), Mx, My, c_columna, c_columna, d * 100.0)
    bo_cm = 4.0 * lado * 100.0
    Vc = flexion.vc_punzonamiento(bo_cm, d * 100.0, fc,
                                  c_columna * 100.0, c_columna * 100.0)
    phiVc = PHI_CORTE * Vc
    return {"aplica": True, "d": d, "bo": bo_cm / 100.0, "lado_critico": lado,
            "Q_dentro": round(dentro, 3), "Vu": round(Vu, 3),
            "Vc": Vc, "phiVc": phiVc, "cumple": Vu <= phiVc,
            "coef": Vc * 1000.0 / (math.sqrt(fc) * bo_cm * d * 100.0),
            "aprovechamiento": Vu / phiVc if phiVc else float("inf")}


def verificar_cabezal(P: float, Mx: float, My: float, m: int, n: int,
                      s: float, D: float, h_cabezal: float, fc: float,
                      Q_adm_pilote: float, c_columna: float = 0.0,
                      fy: float = 4200.0,
                      ultimas: tuple[float, float, float] | None = None,
                      fc_pilote: float | None = None, con_sismo: bool = False,
                      db_cm: float = DB_PARRILLA,
                      arranques: tuple[int, int] | None = None) -> dict:
    """Chequeo del grupo y del cabezal, con cada cosa por separado.

    Args:
        P, Mx, My: cargas de SERVICIO en la base de la columna. Con ellas, más el peso
                   del cabezal, se revisa el pilote (C.15.2.2). No incluyen el suelo
                   que haya encima del cabezal.
        ultimas:   (Pu, Mux, Muy) MAYORADAS, para el concreto (C.15.2.1). Sin ellas se
                   toma 1.6 veces las de servicio, que cubre cualquier mezcla de carga
                   muerta y viva; con las de verdad el cabezal suele salir más bajo.
        c_columna: lado de la columna [m]. Sin él no hay sección crítica.
        fc_pilote: f'c del pilote [kg/cm²]; None = el del cabezal.
        con_sismo: si las de servicio incluyen el sismo, D + L + 0.7E (0.33·f'c·Ag en la
                   ecuación C.15-4).
        db_cm:     la barra más gruesa de la parrilla [cm].
        arranques: las barras de la columna, (cuántas, número): (8, 6) son 8 #6. Con ellas
                   se revisa cómo pasa la carga al cabezal (C.15.8).

    `anclaje_x` y `anclaje_y` dicen si la parrilla va recta o con gancho desde la cara de la
    columna (C.15.6), con las barras de `db_cm`.
    `no_cumple` es la lista de lo que falla y `falta`, la de lo que no se pudo revisar.
    `cumple_todo` es True, False o, si nada falla pero falta algo, None.
    """
    con_columna = bool(c_columna and c_columna > 0)
    supuestas = ultimas is None
    if supuestas:
        ultimas = tuple(FACTOR_MAYORADO * x for x in (P, Mx, My))
    pos = malla_rectangular(m, n, s)
    rep, rep_u = reparto_cargas(P, Mx, My, pos), reparto_cargas(*ultimas, pos)
    ef = eficiencia_grupo(m, n, s, D)
    geom = borde_minimo(m, n, s, D)
    d = _d_cabezal(h_cabezal, RECUBRIMIENTO, db_cm)

    peso = GAMMA_CONCRETO * geom["area"] * h_cabezal / (m * n)      # del cabezal, por pilote
    Q_max = rep["Q_max"] + peso
    Q_adm_efectiva = Q_adm_pilote * ef["eficiencia"]
    pilote = capacidad_concreto_pilote(Q_max, rep_u["Q_max"] + 1.2 * peso, D,
                                       fc_pilote or fc, con_sismo)
    if m * n == 1:
        pun = {"aplica": False, "d": d, "cumple": True, "motivo": "la columna queda encima del pilote"}
    else:                               # el más cargado siempre es uno de esquina
        borde = D / 2.0 + geom["borde_libre"]
        pun = punzonamiento_cabezal(rep_u["Q_max"], D, h_cabezal, fc,
                                    borde_x=borde, borde_y=borde, db_cm=db_cm,
                                    ancho=min(geom["Bx"], geom["By"]) if 1 in (m, n) else None)
    pun_col = punzonamiento_columna(ultimas[0], c_columna, h_cabezal, fc, pos, rep_u["cargas"],
                                    D=D, Mx=ultimas[1], My=ultimas[2],
                                    cabezal=(geom["Bx"], geom["By"]), db_cm=db_cm)

    resultado = {
        "posiciones": pos, "reparto": rep, "reparto_mayorado": rep_u, "ultimas": ultimas,
        "ultimas_supuestas": supuestas,
        "grupo": ef, "pilote": pilote, "punzonamiento": pun,
        "punzonamiento_columna": pun_col,
        "altura": {"d": d, "minimo": D_MIN_CABEZAL, "cumple": d >= D_MIN_CABEZAL},
        "geometria": geom,
        "Q_adm_pilote": Q_adm_pilote, "Q_adm_efectiva": Q_adm_efectiva,
        "capacidad": {"Q_max": Q_max, "peso_propio": peso, "Q_adm_efectiva": Q_adm_efectiva,
                      "cumple": Q_max <= Q_adm_efectiva},
    }
    revisado = {
        "capacidad del suelo": resultado["capacidad"]["cumple"],
        "concreto del pilote (C.15.11.3)": pilote["cumple"],
        "separación entre pilotes": ef["separacion_suficiente"],
        "pilotes a tracción": not (rep["hay_traccion"] or rep_u["hay_traccion"]),
        "altura sobre el refuerzo (C.15.7)": resultado["altura"]["cumple"],
        "punzonamiento del pilote": pun["cumple"],
        "punzonamiento de la columna": pun_col.get("cumple", True),
    }
    if con_columna:
        for eje, ancho in (("x", geom["By"]), ("y", geom["Bx"])):
            mo = momento_cara_columna(pos, rep_u["cargas"], c_columna, eje=eje)
            fl = acero_cabezal(mo["Mu"], ancho, h_cabezal, fc, fy, db_cm=db_cm)
            co = cortante_una_direccion(pos, rep_u["cargas"], c_columna, d, ancho, fc,
                                        eje=eje, D=D)
            resultado[f"momento_{eje}"], resultado[f"flexion_{eje}"] = mo, fl
            resultado[f"cortante_{eje}"] = co
            revisado[f"cortante en {eje}"] = co["cumple"]
            revisado[f"flexión en {eje}"] = fl["cuantia"]["seccion_suficiente"]
            As = fl["As_req_cm2"]                       # infinito si el momento no cabe
            n = math.ceil(As / (math.pi / 4 * db_cm ** 2)) if math.isfinite(As) else 1
            largo = geom["Bx" if eje == "x" else "By"]
            an = _anclaje({"d": d * 100.0, "n": n, "db": db_cm, "uso": 1.0}, mo["Mu"], ancho,
                          (largo - c_columna) / 2, h_cabezal, fc, fy)
            resultado[f"anclaje_{eje}"] = an
            revisado[f"anclaje de la parrilla en {eje} (C.15.6)"] = an["forma"] != "no alcanza"
        union = _entra(_union(arranques, ultimas[0], (c_columna, c_columna), fc, fy), h_cabezal,
                       {"db": db_cm}, {"db": db_cm})["union"]
        resultado["arranques"] = union
        if union:
            revisado["arranques de la columna (C.15.8)"] = union["cumple"]

    resultado["no_cumple"] = [k for k, ok in revisado.items() if not ok]
    resultado["falta"] = [] if con_columna else ["punzonamiento de la columna",
                                                 "cortante en una dirección", "flexión",
                                                 "anclaje de la parrilla (C.15.6)"]
    resultado["cumple_todo"] = (False if resultado["no_cumple"]
                                else None if resultado["falta"] else True)
    return resultado


# ══════════════════════════════════════════════════════════════════════════════
# FLEXIÓN, CORTANTE Y GEOMETRÍA DEL CABEZAL
# ══════════════════════════════════════════════════════════════════════════════

def momento_cara_columna(posiciones: list[tuple[float, float]],
                         cargas: list[float], c_columna: float,
                         eje: str = "x") -> dict:
    """Momento en la cara de la columna, por las reacciones de los pilotes.

    La sección crítica del cabezal es la cara de la columna (C.15.4.2). Solo
    aportan los pilotes que quedan MÁS ALLÁ de esa cara: los de adentro
    descargan directo por la biela y no flectan el cabezal.

        Mu = Σ Qi · (|xi| − c/2)      para los pilotes con |xi| > c/2, de UN lado

    Una sección toma las fuerzas de un solo lado (C.15.4.1): se calculan los dos y
    queda el mayor.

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

    lados = []
    for signo in (1.0, -1.0):
        aportan = [{"pos": pos, "Q": q, "brazo": signo * pos[idx] - cara}
                   for pos, q in zip(posiciones, cargas)
                   if signo * pos[idx] > cara and q > 0]
        lados.append((sum(p["Q"] * p["brazo"] for p in aportan), aportan))
    M, aportan = max(lados, key=lambda lado: lado[0])

    return {"Mu": M, "cara": cara, "eje": eje, "pilotes_que_aportan": aportan,
            "n_aportan": len(aportan)}


def cortante_una_direccion(posiciones: list[tuple[float, float]],
                           cargas: list[float], c_columna: float,
                           d: float, B_cabezal: float, fc: float,
                           eje: str = "x", *, D: float) -> dict:
    """Cortante de lado a lado del cabezal, sin estribos y con el lado más cargado.

    En la sección a 'd' de la cara de la columna (C.15.5.2) cada pilote aporta lo que
    dice C.15.5.4 según dónde caiga su centro; `D` es el diámetro del pilote.

    En un cabezal alto esa sección queda más allá de los pilotes y el cortante da
    cero. criterio: CR15.5.4 pide entonces un límite en la cara de la columna y no da
    el número; se toma el doble de φVc con la reacción entera, que es donde queda la
    interpolación cuando el centro del pilote cae justo en la sección.
    """
    if d <= 0:
        raise ValueError("d debe ser > 0")
    idx = 0 if eje == "x" else 1
    cara = c_columna / 2.0
    seccion = cara + d

    def V(desde):
        return max(sum(q * _afuera(signo * pos[idx] - desde, D)
                       for pos, q in zip(posiciones, cargas) if q > 0)
                   for signo in (1.0, -1.0))

    Vu, Vu_cara = V(seccion), V(cara)
    phiVc = PHI_CORTE * flexion.vc_unidireccional(B_cabezal * 100.0,
                                                  d * 100.0, fc)
    uso = max(Vu / phiVc, Vu_cara / (2.0 * phiVc))
    return {"Vu": Vu, "phiVc": phiVc, "seccion_critica": seccion,
            "Vu_cara": Vu_cara, "phiVc_cara": 2.0 * phiVc,
            "cumple": uso <= 1.0, "aprovechamiento": uso}


def acero_cabezal(Mu: float, B_cabezal: float, h_cabezal: float,
                  fc: float, fy: float,
                  recubrimiento: float = RECUBRIMIENTO,
                  db_cm: float = DB_PARRILLA) -> dict:
    """Acero de flexión del cabezal en una dirección, con mínimo por retracción.

    El As sale para el ancho COMPLETO del cabezal, no por metro: el cabezal es
    una pieza, no una franja continua como la zapata corrida de un muro.
    """
    d = _d_cabezal(h_cabezal, recubrimiento, db_cm)
    b_cm, d_cm = B_cabezal * 100.0, d * 100.0
    As = flexion.as_flexion(Mu, b_cm, d_cm, fc, fy)
    As_min = flexion.cuantia_retraccion(fy) * b_cm * h_cabezal * 100.0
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
    """σ'v promedio de cada estrato, descontando el agua.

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

        sigma_nf = sigma_techo + gamma * seco
        sigma_base = sigma_nf + gamma_ef * sumergido
        sigma_medio = ((sigma_techo + sigma_nf) / 2.0 * seco
                       + (sigma_nf + sigma_base) / 2.0 * sumergido) / dl

        salida.append({**e, "z_techo": z_techo, "z_base": z_base,
                       "z_medio": (z_techo + z_base) / 2.0,
                       "sigma_v_techo": sigma_techo,
                       "sigma_v_base": sigma_base,
                       "sigma_v_medio": sigma_medio,
                       "sumergido_m": sumergido})
        z_techo, sigma_techo = z_base, sigma_base

    return salida


def beta_desde_phi(phi_grados: float, k0_factor: float = 1.0,
                   interfaz: float = INTERFAZ) -> float:
    """β = K · interfaz · tan φ, con K = K₀ = 1 − sen φ.

    Es la estimación de Burland para pilote sin desplazamiento (preexcavado).
    Para pilote hincado el hincado densifica y K sube: eso se pasa con
    `k0_factor` (1.5–2.0 es lo usual), no se esconde adentro.

    `interfaz` es la parte de la fricción del suelo que toma la cara del pilote: 2/3
    si no hay ensayos de la obra (H.4.7.2(b)); 1.0 es el Burland original, con δ = φ.
    """
    if not 0 < phi_grados < 90:
        raise ValueError(f"φ fuera de rango: {phi_grados}")
    phi = math.radians(phi_grados)
    k0 = 1.0 - math.sin(phi)
    return k0_factor * k0 * interfaz * math.tan(phi)


def _friccion_media(beta: float, capa: dict, limitar: bool) -> tuple[float, bool]:
    """(fs media de la capa, si llega al tope) con fs = β·σ'v. El tope va en cada punto: σ'v crece con
    la profundidad, y topar el promedio cuenta de más si la capa pasa de FS_LIMITE a mitad de camino.

    Args:
        capa: una de `esfuerzo_efectivo`
    """
    if not limitar or beta * capa["sigma_v_base"] <= FS_LIMITE:
        return beta * capa["sigma_v_medio"], False
    seco = capa["espesor"] - capa["sumergido_m"]
    en_nf = capa["sigma_v_techo"] + capa["gamma"] * seco
    suma = 0.0
    for a, b, largo in ((capa["sigma_v_techo"], en_nf, seco),
                        (en_nf, capa["sigma_v_base"], capa["sumergido_m"])):
        a, b = beta * a, beta * b
        # la parte del tramo que no llega al tope
        parte = 1.0 if b <= FS_LIMITE else 0.0 if a >= FS_LIMITE else (FS_LIMITE - a) / (b - a)
        suma += largo * ((min(a, FS_LIMITE) + min(b, FS_LIMITE)) / 2.0 * parte + FS_LIMITE * (1.0 - parte))
    return suma / capa["espesor"], True


def friccion_beta(estratos: list[dict], D: float,
                  profundidad_nf: float | None = None,
                  k0_factor: float = 1.0,
                  limitar: bool = True, interfaz: float = INTERFAZ) -> dict:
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
        beta = beta_desde_phi(phi, k0_factor, interfaz)
        fs, topado = _friccion_media(beta, c, limitar)
        suma += fs * c["espesor"]
        detalle.append({"phi": phi, "espesor": c["espesor"], "beta": beta,
                        "sigma_v_medio": c["sigma_v_medio"],
                        "fs_bruto": beta * c["sigma_v_medio"], "fs": fs,
                        "topado": topado,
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
                           alfa: float | None = None, k0_factor: float = 1.0,
                           fs_friccion: float = FS_FRICCION,
                           fs_punta: float = FS_PUNTA,
                           limitar: bool = True, interfaz: float = INTERFAZ) -> dict:
    """Capacidad de un pilote que atraviesa estratos cohesivos Y granulares.

    Cada estrato declara su `tipo`:
        "cohesivo"  → método α, necesita `su` (o `c`)
        "granular"  → método β, necesita `phi`, y `gamma` en TODOS los estratos

    La punta se calcula con el tipo del ÚLTIMO estrato, que es donde apoya.
    Estratigrafías reales casi nunca son de un solo tipo; forzar todo a α o
    todo a β es de donde salen las capacidades que no se parecen al ensayo.
    """
    if not estratos:
        raise ValueError("hace falta al menos un estrato")

    if all(e.get("tipo", "cohesivo") == "cohesivo" for e in estratos):
        estratos = [{"gamma": 1.8, **e} for e in estratos]      # sin arena no se usa
    capas = esfuerzo_efectivo(estratos, profundidad_nf)
    perimetro = math.pi * D
    suma = 0.0
    detalle = []

    for c in capas:
        tipo = c.get("tipo", "cohesivo")
        if tipo == "cohesivo":
            su = c.get("su", c.get("c"))
            if su is None:
                raise ValueError(f"estrato cohesivo sin su/c: {c}")
            a = alfa_nsr(su) if alfa is None else alfa
            fs = a * su
            metodo = f"α={a:.3f}"
        elif tipo == "granular":
            phi = c.get("phi")
            if phi is None:
                raise ValueError(f"estrato granular sin phi: {c}")
            beta = beta_desde_phi(phi, k0_factor, interfaz)
            fs, _topado = _friccion_media(beta, c, limitar)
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
                    fs: float = FS_TRACCION,
                    profundidad_nf: float | None = None) -> dict:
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
        profundidad_nf: nivel freático [m]; por debajo el pilote flota en parte
    """
    if D <= 0 or longitud <= 0:
        raise ValueError("D y longitud deben ser > 0")

    volumen = math.pi * D * D / 4.0 * longitud
    bajo_agua = 0.0 if profundidad_nf is None else max(0.0, longitud - profundidad_nf)
    W = volumen * (gamma_concreto - GAMMA_AGUA * bajo_agua / longitud)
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

    El bloque es un prisma de lados Bx × By, la envolvente de los pilotes (H.4.4.1), que
    baja hasta su punta y corta el suelo por sus caras:

        Qu_bloque = perímetro · Σ(su · ΔL)  +  W_bloque  +  W_cabezal

    donde W_bloque es el peso del suelo encerrado, que también hay que levantar; debajo
    del agua, el sumergido. La falla es suelo contra suelo: α = 1.
    """
    Bx, By = (m - 1) * s + D, (n - 1) * s + D
    perimetro = 2.0 * (Bx + By)

    hasta_la_punta, falta = [], longitud
    for e in estratos:
        if falta > 1e-9:
            hasta_la_punta.append({**e, "espesor": min(e["espesor"], falta)})
            falta -= e["espesor"]
    if falta > 1e-9:
        raise ValueError(f"los estratos llegan a {longitud - falta:.2f} m y el pilote, a "
                         f"{longitud:.2f} m")
    capas = esfuerzo_efectivo(hasta_la_punta, profundidad_nf)

    suma_su_dl = 0.0
    for c in capas:
        su = c.get("su", c.get("c"))
        if su is None:
            raise ValueError(f"estrato sin su/c para el bloque: {c}")
        suma_su_dl += alfa * su * c["espesor"]

    W_bloque = Bx * By * capas[-1]["sigma_v_base"]
    W_cabezal = borde_minimo(m, n, s, D)["area"] * h_cabezal * gamma_concreto
    Qu = perimetro * suma_su_dl + W_bloque + W_cabezal

    return {"Bx": Bx, "By": By, "perimetro": perimetro,
            "suma_su_dl": suma_su_dl, "friccion_bloque": perimetro * suma_su_dl,
            "W_bloque_suelo": W_bloque, "W_cabezal": W_cabezal,
            "Qu_bloque": Qu, "Q_adm_bloque": Qu / fs, "fs": fs}


def verificar_traccion(reparto: dict, Qs_compresion: float, D: float,
                       longitud: float, m: int, n: int, s: float,
                       estratos: list[dict], h_cabezal: float,
                       profundidad_nf: float | None = None,
                       alfa: float = 1.0) -> dict:
    """Chequea los pilotes traccionados por los DOS modos de falla.

    Manda el menor de los dos, que es lo que la práctica pide y lo que la
    intuición suele saltarse: con pilotes juntos, el bloque puede ser bastante
    menos que la suma de los pilotes sueltos.

    El bloque es el de los pilotes que tiran, no el de todos (H.4.4.1): el rectángulo que
    los encierra y, si alguno de adentro no tira, en proporción a los que sí.
    """
    if not reparto["hay_traccion"]:
        return {"aplica": False, "cumple": True,
                "motivo": "ningún pilote traccionado"}

    T_max = abs(reparto["Q_min"])
    n_tracc = len(reparto["traccionados"])
    T_total = sum(abs(q) for q in reparto["cargas"] if q < 0)

    indiv = traccion_pilote(Qs_compresion, D, longitud, profundidad_nf=profundidad_nf)
    filas_x = [i // n for i in reparto["traccionados"]]          # orden de malla_rectangular
    filas_y = [i % n for i in reparto["traccionados"]]
    mt, nt = max(filas_x) - min(filas_x) + 1, max(filas_y) - min(filas_y) + 1
    bloque = bloque_traccion_grupo(mt, nt, s, D, longitud, estratos, h_cabezal,
                                    profundidad_nf, alfa)
    bloque["Q_adm_bloque"] *= n_tracc / (mt * nt)

    cumple_indiv = T_max <= indiv["Q_adm_traccion"]
    cumple_bloque = T_total <= bloque["Q_adm_bloque"]

    return {"aplica": True, "T_max_pilote": T_max, "T_total": T_total,
            "n_traccionados": n_tracc,
            "individual": indiv, "bloque": bloque,
            "cumple_individual": cumple_indiv, "cumple_bloque": cumple_bloque,
            "modo_critico": ("bloque" if not cumple_bloque else
                             "individual" if not cumple_indiv else "ninguno"),
            "cumple": cumple_indiv and cumple_bloque}
