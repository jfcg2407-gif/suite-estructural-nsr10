"""
engine/cortante_viga.py — Cortante de vigas por CAPACIDAD (NSR-10 C.21.5.4, DES).

El cortante de diseño de una viga con disipación especial (DES) NO es el del
análisis, sino el que aparece cuando la viga desarrolla su momento PROBABLE en
ambos extremos:
    Mpr = As · (1.25·fy) · (d − a/2),   a = As·1.25·fy / (0.85·f'c·b),  φ = 1
    Ve  = (Mpr⁻ + Mpr⁺) / ln  +  Vg          (Vg = cortante de gravedad)

En la zona de confinamiento (2h desde la cara), si el cortante sísmico ≥ ½·Ve y
la carga axial es baja, se toma Vc = 0 (C.21.5.4.2). Estribos:
    Vs = Ve/φ − Vc      (φ de `vn_necesario`);   Av·fyt·d / s = Vs   (fyt ≤ 420, C.11.4.2)
    s_conf: `s_max_zona_confinada`, distinta para DES (C.21.5.3.2, Decreto 092
            de 2011) y DMO (C.21.3.4.6);  1er estribo ≤ 50 mm.
    s_resto: `s_max_cortante`, d/2 y 600 mm, o la mitad si Vs es alto (C.11.4.5). Ahí Vc
            cuenta siempre: C.21.5.4.2 solo lo anula en 2h.
    En las dos zonas, el estribo mínimo si Ve > ½·φ·Vc: `s_max_av_min` (C.11.4.6).
    Vs tiene un tope que solo sube con la sección o el f'c: `vs_maximo` (C.11.4.7.9).
En DES la luz libre no baja de 4·d: `luz_libre_minima` (C.21.5.1.2). El ancho tiene
su mínimo en DES y en DMO: `ancho_minimo` (C.21.5.1.3 y C.21.3.4.1).

Puro. M en kN·m, longitudes en m, f'c/fy en MPa, V en kN.
"""
import math

from engine.flexion import revisar_materiales, revisar_numeros

PHI_V = 0.75
PHI_V_FRAGIL = 0.60       # C.9.3.4(a): falla por cortante antes que por flexión
AV_3_MM2 = 2 * 71.0       # estribo Ø3/8" (#3), 2 ramas (cm²·100 → mm²): 2×0.71 cm²


def momento_probable(As_cm2, b_m, d_m, fc, fy, factor_fy=1.25):
    """Momento del acero As con φ=1 y fy amplificado por `factor_fy` (kN·m):
    1.25 → Mpr (DES, C.21.5.4); 1.0 → Mn (DMO, C.21.3.3)."""
    revisar_materiales(fc, fy, "MPa")
    if As_cm2 <= 0:
        return 0.0
    As = As_cm2 * 100.0                       # mm²
    b, d = b_m * 1000.0, d_m * 1000.0         # mm
    fyf = factor_fy * fy                      # MPa
    a = As * fyf / (0.85 * fc * b)            # mm
    return As * fyf * (d - a / 2.0) / 1e6     # N·mm → kN·m


def raiz_fc_mpa(fc):
    """√f'c (MPa) hasta 8.3: en cortante (C.11.1.2) y en los traslapos (C.12.1.2)."""
    revisar_materiales(fc, unidad="MPa")
    return min(math.sqrt(fc), 8.3)


def vn_necesario(Ve_kN, V_Mn_kN):
    """La menor Vn con la que φ·Vn llega a `Ve_kN` en una viga o columna que resiste sismo, en
    DMO o en DES. φ es 0.75, pero baja a 0.60 si Vn no llega a `V_Mn_kN`, el cortante de cuando
    el elemento desarrolla su resistencia nominal a flexión (C.9.3.4(a))."""
    return min(max(Ve_kN / PHI_V, V_Mn_kN), Ve_kN / PHI_V_FRAGIL)


def _redondea(s_mm, lo=50.0):
    return max(lo, math.floor(s_mm / 25.0 + 1e-6) * 25.0)   # múltiplo de 25 mm, ≥ lo


def es_nivel_des(nivel):
    """¿Rigen las reglas de DES? Con "DMO" no, y con "DMI" tampoco: ahí salen las de DMO, que
    piden más. Otro nivel da ValueError: antes caía en DMO sin avisar."""
    n = str(nivel).strip().upper()
    if n not in ("DES", "DMO", "DMI"):
        raise ValueError(f"No se entiende el nivel de disipación «{nivel}»: va DES o DMO.")
    return n == "DES"


def luz_libre_minima(d_mm, nivel="DES"):
    """Luz libre mínima (mm) de una viga de pórtico: 4·d en DES (C.21.5.1.2). En DMO,
    C.21.3.4 no pone ese límite y da 0. Fuente única: la usan `disenar_cortante` y
    `despiece.procesar_vigas`. Las vigas de acople entre muros van por C.21.9.7."""
    return 4.0 * d_mm if es_nivel_des(nivel) else 0.0


def ancho_minimo(h_mm, nivel="DES"):
    """Ancho mínimo (mm) de una viga de pórtico. Fuente única: la usan
    `disenar_cortante` y `despiece.procesar_vigas`.

      DES — C.21.5.1.3, como lo dejó el Decreto 340 de 2012 (pág. 6 del PDF):
            máx(0.3·h; 250 mm)
      DMO — C.21.3.4.1: 200 mm

    ⚠ El texto de 2010 (Decreto 926) decía «el más pequeño de 0.3h y 250 mm». Ya no
    rige: con él pasa una V20x40 DES."""
    return max(0.3 * h_mm, 250.0) if es_nivel_des(nivel) else 200.0


def s_max_zona_confinada(d_mm, db_long_mm, db_estribo_mm, nivel="DES"):
    """Separación máxima (mm) de los estribos de confinamiento de una VIGA, en
    2h desde la cara del apoyo. Fuente única: la usan `disenar_cortante` y
    `despiece.estribos_viga`.

      DES — C.21.5.3.2, como lo dejó el Decreto 092 de 2011 (anexo técnico,
            pág. 30 de 97): mín(d/4; 6·db; 150 mm)
      DMO — C.21.3.4.6: mín(d/4; 8·db; 24·db del estribo; 300 mm)

    ⚠ El texto de 2010 (Decreto 926) trae en C.21.5.3.2 los límites de DMO. Ya
    no rige: con él los estribos de una viga DES quedan más separados de lo
    permitido.

    db_long_mm = barra longitudinal principal MÁS PEQUEÑA. Sin nivel, DES."""
    if es_nivel_des(nivel):
        return min(d_mm / 4.0, 6.0 * db_long_mm, 150.0)            # C.21.5.3.2
    return min(d_mm / 4.0, 8.0 * db_long_mm, 24.0 * db_estribo_mm, 300.0)  # C.21.3.4.6


def s_max_cortante(d_mm, vs_MPa, fc):
    """Separación máxima (mm) de los estribos que toman cortante: mín(d/2; 600 mm)
    (C.11.4.5.1), y la mitad si vs = Vs/(bw·d) pasa de 0.33·√f'c (C.11.4.5.3).
    Fuente única: la usan `disenar_cortante` y, en `despiece`, vigas y columnas."""
    s_max = min(d_mm / 2.0, 600.0)
    return s_max / 2.0 if vs_MPa > 0.33 * raiz_fc_mpa(fc) else s_max


def s_max_av_min(Av_mm2, bw_mm, fc, fyt):
    """Separación (mm) a la que `Av_mm2` da justo el acero mínimo de cortante,
    Av,mín = máx(0.062·√f'c; 0.35)·bw·s/fyt (C.11.4.6.3). Se exige donde
    Vu > ½·φ·Vc (C.11.4.6.1). La usan `disenar_cortante` y `despiece`."""
    return Av_mm2 * min(fyt, 420.0) / (max(0.062 * raiz_fc_mpa(fc), 0.35) * bw_mm)


def vs_maximo(fc):
    """Tope (MPa) de vs = Vs/(bw·d): 0.66·√f'c (C.11.4.7.9). Por encima no alcanza ningún
    estribo: hace falta más sección o más f'c. Fuente única: la usan `disenar_cortante`
    y, en `despiece`, vigas y columnas."""
    return 0.66 * raiz_fc_mpa(fc)


def disenar_cortante(As_sup, As_inf, b_m, h_m, L_m, fc=28.0, fy=420.0,
                     Vg_kN=0.0, db_long_mm=15.9, recub=0.05, nivel="DES",
                     Av_mm2=AV_3_MM2, V2max_kN=None, db_estribo_mm=9.5):
    """
    Cortante de viga por CAPACIDAD según el nivel de disipación:
      DES (C.21.5.4): Ve con Mpr (1.25·fy); Vc=0 en zona confinada si el sismo
        domina (≥ ½ Ve). SIN alternativa: Ve es siempre el de capacidad.
      DMO (C.21.3.3): Ve = el MENOR entre (a) capacidad con Mn (1.0·fy) y
        (b) el cortante de las combos con el sismo DUPLICADO (2E) — igual que
        ACI 318 pórticos intermedios. La ruta (b) salva las vigas de LUZ CORTA,
        donde (a) explota al dividir por ln (bug real 2026-07-12: 245 vigas
        condenadas por capacidad cuando ETABS, que aplica el mín, las pasa). Si con
        ella la viga queda más débil a cortante que a flexión, φ es 0.60 y no 0.75
        (`vn_necesario`).
        Vc normal (la regla Vc=0 es de DES).
    L_m = luz libre, de cara a cara de los apoyos (m). En DES, con menos de 4·d sale
    `cumple_luz` en False y un aviso (C.21.5.1.2). `cumple_ancho` hace lo mismo con
    `b_m` y el `ancho_minimo` de cada nivel.
    As_sup / As_inf en la cara del apoyo (cm²); Vg_kN = cortante de gravedad que
    COEXISTE con el sismo = 1.2(D+SDL) + f_live·L (B.2.4: 0.5/1.0L, NO 1.6L — el
    sismo no coexiste con la viva plena; ACI 318-19 18.6.5 / NSR-10 C.21.5.4.1).
    V2max_kN = |V2| máx de las combos de RESISTENCIA (lector momentos_viga); la
    parte sísmica se reconstruye como E ≈ V2max − Vg → (b) = 2·V2max − Vg. Sin
    V2max (None/0) la ruta (b) no aplica (queda solo capacidad, conservador).
    db_long_mm = diámetro de la barra longitudinal MÁS PEQUEÑA; db_estribo_mm =
    diámetro del estribo (solo cuenta en DMO), #3 por defecto.
    Devuelve M (Mpr o Mn), Ve, Vc, Vs, el `phi`, la `ruta` que gobernó y estribos.
    """
    es_des = es_nivel_des(nivel)
    factor_fy = 1.25 if es_des else 1.0
    revisar_numeros({"Vg_kN": Vg_kN, "V2max_kN": V2max_kN or 0.0}, As_sup=As_sup, As_inf=As_inf,
                    b_m=b_m, h_m=h_m, L_m=L_m, recub=recub)
    if not (b_m > 0 and L_m > 0 and h_m > recub):
        raise ValueError(f"No hay viga de {b_m:g}×{h_m:g} m con {L_m:g} m de luz: va en metros.")
    d_m = max(h_m - recub, 0.1)
    d, b = d_m * 1000.0, b_m * 1000.0          # mm
    luz = float(L_m)

    Mpr_neg = momento_probable(As_sup, b_m, d_m, fc, fy, factor_fy)
    Mpr_pos = momento_probable(As_inf, b_m, d_m, fc, fy, factor_fy)
    V_cap = (Mpr_neg + Mpr_pos) / luz          # cortante sísmico por capacidad (kN)
    Vg_abs = abs(float(Vg_kN))
    Ve = V_Mn = V_cap + Vg_abs                 # en DES, con Mpr: más que con Mn
    ruta = "capacidad"
    Ve_2E = None
    if not es_des and V2max_kN:
        # (b) C.21.3.3: combos con el sismo al DOBLE. E ≈ V2max − Vg (la parte
        # sísmica de la combo gobernante) → Vg + 2·(V2max − Vg) = 2·V2max − Vg.
        # El max() cubre la combo gobernante SIN sismo (no hay E que duplicar).
        v2 = abs(float(V2max_kN))
        Ve_2E = max(v2, 2.0 * v2 - Vg_abs)
        if Ve_2E < Ve:
            Ve, ruta = Ve_2E, "2E (C.21.3.3b)"

    # Vc = 0 en zona confinada si el sismo domina (≥ ½ Ve) — C.21.5.4.2 (SOLO DES)
    vc_cero = bool(es_des and Ve > 0 and V_cap >= 0.5 * Ve)
    Vc_seccion = 0.17 * raiz_fc_mpa(fc) * b * d / 1000.0             # kN
    Vc = 0.0 if vc_cero else Vc_seccion
    Vn = vn_necesario(Ve, 0.0 if es_des else V_Mn)
    phi = PHI_V if es_des or max(Vn, Vc) >= V_Mn else PHI_V_FRAGIL
    Vs = max(Vn - Vc, 0.0)                     # kN

    fyt = min(fy, 420.0)                       # C.11.4.2

    def separaciones(Vs_kN):
        """(la que pide ese Vs, la máxima), en mm. El mínimo de C.11.4.6.1, con el Vc de la
        sección: C.21.5.4.2 solo lo anula en 2h."""
        s_max = s_max_cortante(d, Vs_kN * 1000.0 / (b * d), fc)
        if Ve > 0.5 * phi * Vc_seccion:
            s_max = min(s_max, s_max_av_min(Av_mm2, b, fc, fyt))
        return (Av_mm2 * fyt * d / (Vs_kN * 1000.0)) if Vs_kN > 0 else d / 2.0, s_max

    s_conf_max = s_max_zona_confinada(d, db_long_mm, db_estribo_mm, nivel)
    s_req, s_max = separaciones(Vs)
    s_req_resto, s_max_resto = separaciones(max(Vn - Vc_seccion, 0.0))
    s_conf = _redondea(min(s_req, s_conf_max, s_max))
    s_resto = _redondea(min(s_req_resto, s_max_resto))

    avisos = []
    luz_min = luz_libre_minima(d, nivel) / 1000.0                    # m
    cumple_luz = luz >= luz_min - 1e-9
    if not cumple_luz:
        avisos.append(f"La luz libre es {luz:g} m y en DES no puede bajar de 4·d = "
                      f"{luz_min:g} m (C.21.5.1.2) — bajar la altura o alargar la luz.")
    ancho_min = ancho_minimo(h_m * 1000.0, nivel)                    # mm
    cumple_ancho = b >= ancho_min - 1e-6
    if not cumple_ancho:
        en, numeral = ("DES", "C.21.5.1.3") if es_des else ("DMO", "C.21.3.4.1")
        avisos.append(f"El ancho es {b/10:g} cm y en {en} no puede bajar de "
                      f"{ancho_min/10:g} cm ({numeral}) — ensanchar la viga.")
    # Tope C.11.4.7.9: Vs ≤ 0.66·√f'c·b·d (fc en MPa — 2.2 es el coef. de kg/cm²)
    excede_tope = Vn > Vc + vs_maximo(fc) * b * d / 1000.0
    if excede_tope:
        avisos.append("Ve excede la resistencia máxima a cortante — aumentar la sección.")

    # `_redondea` tiene un piso constructivo de 50 mm. Redondear hacia abajo es
    # conservador en todo lo demás, pero ese piso NO: si el cortante pide menos
    # separación, el estribo a 50 mm no da el Vs y la salida era idéntica a la
    # de una viga que sí cumple.
    #
    # El tope de C.11.4.7.9 NO lo tapa: solo coinciden en vigas angostas. El
    # hueco se abre en cuanto b > 342 mm (= Av·fy/50 ÷ 0.66·√f'c) y ahí crece
    # con el ancho — hasta 15 % de déficit en una V40, 32 % en una V50 y 43 %
    # en una V60, sin un solo aviso. Medido y acotado en
    # tests/test_cortante_viga.py::TestPisoDe50mm.
    #
    # No se sube el diámetro por cuenta propia: `Av_mm2` es un parámetro y esa
    # decisión —estribo mayor, más ramas o más sección— es de quien diseña.
    # En 2h es donde menos separación se pide: si ahí alcanza, en el resto también.
    cumple_cortante = s_conf <= s_req + 1e-9
    if not cumple_cortante:
        avisos.append(
            f"El estribo de {Av_mm2:.0f} mm² a {s_conf:.0f} mm no alcanza el Vs "
            f"requerido (pide {s_req:.0f} mm y el mínimo constructivo son 50 mm) — "
            f"subir el diámetro del estribo, agregar ramas o aumentar la sección.")
    if s_conf > s_max + 1e-9:
        cumple_cortante = False
        avisos.append(
            f"La separación máxima por cortante es {s_max:.0f} mm (C.11.4.5) y el "
            f"mínimo constructivo son 50 mm — aumentar la altura.")
    cumple_cortante = cumple_cortante and not excede_tope

    return {
        "nivel": "DES" if es_des else "DMO",
        "Mpr_neg": round(Mpr_neg, 1), "Mpr_pos": round(Mpr_pos, 1),
        "V_cap": round(V_cap, 1), "Vg": round(Vg_abs, 1),
        "ruta": ruta, "Ve_2E": round(Ve_2E, 1) if Ve_2E is not None else None,
        "Ve": round(Ve, 1), "Vc": round(Vc, 1), "Vs": round(Vs, 1), "phi": phi,
        "vc_cero": vc_cero, "s_conf_m": round(s_conf / 1000.0, 3),
        "s_resto_m": round(s_resto / 1000.0, 3), "zona_conf_m": round(2 * h_m, 2),
        "s_req_mm": round(s_req, 1), "cumple_cortante": cumple_cortante,
        "cumple_luz": cumple_luz, "cumple_ancho": cumple_ancho,
        "estribos": (f'Ø3/8" (#3): 1@5, @{s_conf/10:.1f} en 2h={2*h_m*100:.0f} cm, '
                     f'resto @{s_resto/10:.1f} cm'),
        "avisos": avisos,
    }
