"""
Memoria de cálculo en texto — lo que lee el revisor, no la máquina.

Los módulos de cálculo devuelven diccionarios: exactos, completos e ilegibles.
Una memoria de cálculo es otra cosa — tiene que dejar RASTREAR cada número
hasta la fórmula y el dato que lo produjo, porque quien la revisa no va a
correr el código: va a seguir la cuenta con una calculadora.

Criterios de este módulo:

  · Cada resultado va con la fórmula que lo generó, no solo el valor.
  · Los veredictos son explícitos y comparan contra el mínimo exigido.
  · Lo que NO se verificó se dice. Una memoria que calla lo que no cubrió es
    peor que una que no existe, porque da confianza falsa.
  · Sin dependencias: texto plano, para que la memoria salga igual en la app,
    en un correo o en un archivo.

Módulo PURO.
"""
from __future__ import annotations

import math
import textwrap

ANCHO = 78


def _linea(car: str = "─") -> str:
    return car * ANCHO


def _titulo(txt: str) -> list[str]:
    return [_linea("═"), txt.upper().center(ANCHO), _linea("═"), ""]


def _seccion(txt: str) -> list[str]:
    return ["", txt.upper(), _linea(), ""]


def _dato(etiqueta: str, valor, unidad: str = "", formula: str = "") -> str:
    """Una línea de dato: etiqueta, valor con unidad y, si la hay, la fórmula."""
    if isinstance(valor, float):
        v = f"{valor:>12,.3f}"
    elif isinstance(valor, bool):
        v = f"{'SÍ' if valor else 'NO':>12}"
    else:
        v = f"{valor:>12}"
    base = f"  {etiqueta:<34}{v} {unidad:<10}"
    return base + (f" {formula}" if formula else "")


def _veredicto(nombre: str, valor: float, minimo: float, cumple: bool,
               unidad: str = "") -> str:
    marca = "CUMPLE" if cumple else "NO CUMPLE"
    return (f"  {nombre:<34}{valor:>12,.3f} {unidad:<6}"
            f" ≥ {minimo:>6,.2f}   {marca}")


def _tope(nombre: str, valor: float, maximo: float, cumple: bool,
          unidad: str = "", decimales: int = 2, nota: str = "") -> str:
    marca = "CUMPLE" if cumple else "NO CUMPLE"
    return (f"  {nombre:<34}{valor:>12,.3f} {unidad:<6}"
            f" ≤ {maximo:>6,.{decimales}f}   {marca}{nota}")


def _sin_solucion(analisis: dict) -> list[str]:
    """Un análisis pedido que no se pudo hacer: se dice, no se omite."""
    return ["  SIN SOLUCIÓN — esta verificación NO está hecha:",
            *textwrap.wrap(analisis["motivo"], ANCHO - 4,
                           initial_indent="  ", subsequent_indent="  ")]


# ══════════════════════════════════════════════════════════════════════════════
# MURO DE CONTENCIÓN
# ══════════════════════════════════════════════════════════════════════════════

def _con_que_sobrecarga(chequeo: dict) -> str:
    """'   (sobrecarga detrás del talón)', o '   (sin sobrecarga)'."""
    caso = chequeo["sobrecarga"]
    return f"   ({caso})" if caso.startswith("sin") else f"   (sobrecarga {caso})"


def memoria_muro(resultado: dict, geometria: dict, suelo: dict,
                 diseno: dict | None = None, sismo: dict | None = None,
                 global_: dict | None = None,
                 proyecto: str = "") -> str:
    """Memoria del muro en voladizo a partir de los resultados de los módulos.

    Args:
        resultado: salida de muro_contencion.verificar
        geometria: dict con H, t_zapata, L_base, a_punta, t_pantalla
        suelo:     dict con gamma_relleno, phi_grados, sigma_adm, mu_friccion
        diseno:    salida de muro_contencion.disenar (opcional)
        sismo:     salida de muro_contencion.verificar_sismo (opcional)
        global_:   salida de verificar_estabilidad_global (opcional)
    """
    L = []
    L += _titulo("memoria de cálculo — muro de contención en voladizo")
    if proyecto:
        L.append(f"  Proyecto: {proyecto}")
        L.append("")
    L.append("  Norma: NSR-10 · Títulos C (concreto) y H (geotecnia)")
    L.append("  Unidades: m, Tn, Tn/m², kg/cm²")

    L += _seccion("1. geometría")
    for k, u in (("H", "m"), ("t_zapata", "m"), ("L_base", "m"),
                 ("a_punta", "m"), ("t_pantalla", "m")):
        if k in geometria:
            L.append(_dato(k.replace("_", " "), float(geometria[k]), u))
    pes = resultado["pesos"]
    L.append(_dato("altura de pantalla", pes["h_pantalla"], "m",
                   "= H − t_zapata"))
    L.append(_dato("longitud de talón", pes["L_talon"], "m",
                   "= L_base − a_punta − t_pantalla"))

    L += _seccion("2. suelo y materiales")
    for k, u in (("gamma_relleno", "Tn/m³"), ("phi_grados", "°"),
                 ("sigma_adm", "Tn/m²"), ("mu_friccion", "—")):
        if k in suelo:
            L.append(_dato(k.replace("_", " "), float(suelo[k]), u))
    agua, llave = resultado["agua"], resultado["llave"]
    hay_agua = agua["altura_m"] > 0
    if hay_agua:
        L.append(_dato("gamma sat", agua["gamma_sat"], "Tn/m³", "relleno saturado"))
        L.append(_dato("altura del agua", agua["altura_m"], "m", "hw, desde el fondo de la zapata"))

    emp = resultado["empuje"]
    L += _seccion("3. empujes")
    rankine = math.tan(math.radians(45.0 - suelo["phi_grados"] / 2.0)) ** 2
    reposo = 1.0 - math.sin(math.radians(suelo["phi_grados"]))
    L.append(_dato("Ka", emp["ka"], "—", "= tan²(45 − φ/2)  [Rankine]"
                   if abs(emp["ka"] - rankine) < 5e-4 else
                   "= 1 − sen φ, en reposo (H.6.4.3)" if abs(emp["ka"] - reposo) < 5e-4 else
                   f"dado; el de Rankine con φ es {rankine:.3f}"))
    L.append(_dato("Kp", resultado["pasivo"]["kp"], "—", "= tan²(45 + φ/2)"))
    L.append(_dato("Ea (relleno)", emp["Ea"], "Tn/m",
                   "con γ, y γsat − γw bajo el agua" if hay_agua else "= ½·Ka·γ·H²"))
    if hay_agua:
        L.append(_dato("E del agua", emp["Eagua"], "Tn/m", "= ½·γw·hw²"))
    if emp["Eq"]:
        L.append(_dato("Eq (sobrecarga)", emp["Eq"], "Tn/m", "= Ka·q·H"))
    L.append(_dato("E total", emp["E"], "Tn/m"))
    L.append(_dato("brazo", emp["brazo"], "m", "media ponderada"))
    L.append(_dato("M volcador", emp["M_volcador"], "Tn·m/m", "= E · brazo"))
    if hay_agua:
        L.append(_dato("U (subpresión)", agua["U_Tn_m"], "Tn/m", "= ½·γw·hw·L_base"))
        L.append(_dato("M de la subpresión", agua["M_U_Tn_m"], "Tn·m/m",
                       "= U·⅔·L_base, también vuelca"))
        L.append("")
        L += textwrap.wrap(resultado["drenaje"], ANCHO - 4, initial_indent="  ",
                           subsequent_indent="  ")
    if not resultado["pasivo"]["Ep"] or resultado["deslizamiento"][
            "F_resistente"] == pes["W"] * suelo.get("mu_friccion", 0):
        L.append("")
        L.append("  Nota: el empuje pasivo NO se considera estabilizante. Ese")
        L.append("  suelo delante de la punta puede excavarse después.")

    L += _seccion("4. pesos estabilizadores")
    L.append(f"  {'pieza':<20}{'W [Tn/m]':>12}{'brazo [m]':>12}"
             f"{'M [Tn·m/m]':>14}")
    L.append("  " + "─" * (ANCHO - 4))
    for d in pes["detalle"]:
        L.append(f"  {d['pieza']:<20}{d['W']:>12,.3f}{d['brazo']:>12,.3f}"
                 f"{d['M']:>14,.3f}")
    L.append("  " + "─" * (ANCHO - 4))
    L.append(f"  {'TOTAL':<20}{pes['W']:>12,.3f}{'':>12}"
             f"{pes['M_estabilizador']:>14,.3f}")
    con_q = len(resultado["casos"]) > 1
    if con_q:
        L.append("")
        L.append("  Nota: la sobrecarga empuja y no se cuenta en estos pesos: es")
        L.append("  variable. Las presiones se revisan sin ella, con ella en todo el")
        L.append("  relleno y con ella solo detrás del talón.")

    L += _seccion("5. verificaciones de estabilidad")
    vol, des, cap = (resultado["volcamiento"], resultado["deslizamiento"],
                     resultado["capacidad_portante"])
    L.append(_veredicto("FS volcamiento", vol["FS"], vol["minimo"],
                        vol["cumple"]))
    if llave["aplica"]:
        L.append(_dato("ΔEp de la llave", llave["delta_Ep"], "Tn/m",
                       "suelo de cimentación, con Kp"))
    if hay_agua or llave["aplica"]:
        L.append(_dato("fuerza que resiste", des["FS_sin_pasivo"] * emp["E"], "Tn/m",
                       "= μ·" + ("(W − U)" if hay_agua else "W")
                       + (" + ΔEp" if llave["aplica"] else "")))
    L.append(_veredicto("FS deslizamiento", des["FS_sin_pasivo"], des["minimo"],
                        des["cumple"]))
    if des["FS"] != des["FS_sin_pasivo"]:
        L.append(_dato("  con el empuje pasivo", des["FS"], "",
                       "no cuenta para el veredicto (H.6.7(b))"))
    pre, exc = resultado["presiones"], resultado["excentricidad"]
    en_pre, en_exc = (_con_que_sobrecarga(c) if con_q else ""
                      for c in (pre, exc))
    L.append(_tope("σ máxima", pre["sigma_max"], cap["sigma_adm"], cap["cumple"],
                   "Tn/m²", nota=en_pre))
    L.append(_dato("σ mínima", pre["sigma_min"], "Tn/m²"))
    L.append(_dato("excentricidad", exc["e"], "m", "= L/2 − x_resultante"))
    L.append(_tope("e/B", exc["e_B"], exc["maximo"], exc["cumple"], decimales=3,
                   nota=en_exc))
    desplante = resultado["desplante"]
    if desplante["cumple"] is not None:
        L.append(_veredicto("desplante", desplante["D"], desplante["minimo"],
                            desplante["cumple"], "m"))

    if global_ and global_.get("valido"):
        L += _seccion("6. estabilidad global")
        L.append(_veredicto("FS global (círculo crítico)", global_["FS"],
                            global_["minimo"], global_["cumple"]))
        c = global_["circulo"]
        L.append(_dato("centro xc", c["xc"], "m"))
        L.append(_dato("centro yc", c["yc"], "m"))
        L.append(_dato("radio", c["R"], "m"))
        L.append(_dato("círculos evaluados", global_["evaluados"]))
        if global_["kh"] > 0:
            L.append(f"  Análisis seudo-estático con kh = {global_['kh']:g} (H.5.2.5).")
        for aviso in global_["avisos"]:
            L += textwrap.wrap("ATENCIÓN: " + aviso, ANCHO - 4, initial_indent="  ",
                               subsequent_indent="  ")
        sc = global_["sobrecarga"]
        L.append("")
        L.append(f"  El muro entra como sobrecarga de {sc['presion']:,.3f} "
                 f"Tn/m² (solo concreto:")
        L.append(f"  el relleno ya está en el perfil del terreno).")

    elif global_:
        L += _seccion("6. estabilidad global")
        L += _sin_solucion(global_)

    if sismo and sismo.get("valido"):
        L += _seccion("7. verificación sísmica (mononobe-okabe)")
        vol, des, exc, cap = (sismo[k] for k in ("volcamiento", "deslizamiento",
                                                 "excentricidad", "capacidad_portante"))
        caso = sismo["casos"][vol["sobrecarga"]]
        s, inercia = caso["sismo"], caso["inercia"]
        hay_q = len(sismo["casos"]) > 1
        en = {k: (_con_que_sobrecarga(c) if hay_q else "")
              for k, c in (("vol", vol), ("des", des), ("exc", exc),
                           ("pre", sismo["presiones"]))}
        L.append(_dato("kh", s["kh"], "—"))
        L.append(_dato("θ", s["theta_grados"], "°", "= arctan(kh/(1−kv))"))
        L.append(_dato("Kae", s["kae"], "—"))
        L.append(_dato("Pae", s["Pae"], "Tn/m", "= ½·Kae·γ·H²·(1−kv)"))
        L.append(_dato("ΔPae dinámico", s["delta_Pae"], "Tn/m",
                       "actúa a 0.6H (Seed-Whitman)"))
        L.append(_dato("E total", s["E"], "Tn/m",
                       "relleno y sobrecarga" if hay_q else "= Pae"))
        L.append(_dato("inercia kh·W", inercia["F"], "Tn/m",
                       "muro, relleno del talón" + (" y sobrecarga" if hay_q else "")))
        L.append(_dato("M volcador", caso["M_volcador"], "Tn·m/m",
                       "empuje + inercia en cada centroide"))
        L.append(_dato("M estabilizador", caso["M_estabilizador"], "Tn·m/m",
                       "= (1−kv)·Σ W·brazo"))
        if sismo["llave"]["aplica"]:
            L.append(_dato("ΔEp de la llave", sismo["llave"]["delta_Ep"], "Tn/m",
                           "suelo de cimentación, con Kpe"))
        elif "motivo" in sismo["llave"]:
            L.append(f"  La llave no cuenta: {sismo['llave']['motivo']}")
        L.append(_veredicto("FS volcamiento sismo", vol["FS"], vol["minimo"],
                            vol["cumple"]) + en["vol"])
        L.append(_veredicto("FS deslizamiento sismo", des["FS"], des["minimo"],
                            des["cumple"]) + en["des"])
        L.append(_tope("e/B sismo", exc["e_B"], exc["maximo"], exc["cumple"],
                       decimales=3, nota=en["exc"]))
        L.append(_tope("σ máxima sismo", cap["sigma_max"], cap["sigma_adm"],
                       cap["cumple"], "Tn/m²", nota=en["pre"]))
    elif sismo:
        L += _seccion("7. verificación sísmica (mononobe-okabe)")
        L += _sin_solucion(sismo)

    if diseno and not diseno["valido"]:
        L += _seccion("8. refuerzo")
        L += _sin_solucion(diseno)
    elif diseno:
        L += _seccion("8. refuerzo")
        for pieza, p in (("PANTALLA", diseno["pantalla"]), ("PUNTA", diseno["punta"]),
                         ("TALON", diseno["talon"]),
                         ("TALÓN, CARA DE ABAJO", diseno["talon"]["inferior"])):
            if not p.get("As_req_cm2_m"):
                continue
            L.append(f"  {pieza}")
            L.append(_dato("Mu", p["Mu"], "Tn·m/m", p["combinacion"] + (
                f", {en}" if (en := p.get("sobrecarga", "")).startswith("sobrecarga")
                else f", sobrecarga {en}" if en and en != "sin sobrecarga" else "")))
            L.append(_dato("d útil", p.get("d_cm", 0.0), "cm"))
            L.append(_dato("As por flexión", p.get("As_flexion_cm2_m", 0.0),
                           "cm²/m"))
            L.append(_dato("As mínimo", p.get("As_min_cm2_m", 0.0), "cm²/m"))
            L.append(_dato("As requerido", p["As_req_cm2_m"], "cm²/m",
                           "manda el mínimo" if p.get("manda_minimo") else ""))
            L.append(f"  {'refuerzo':<34}{p['refuerzo']['texto']:>12}")
            if "refuerzo_horizontal" in p:
                As_h = p["As_horizontal_cm2_m"]
                rho = As_h / (geometria["t_pantalla"] * 1e4)
                L.append(_dato("As horizontal", As_h, "cm²/m", f"{rho:.4f}·b·t (C.14.3.3)"))
                L.append(f"  {'refuerzo horizontal':<34}"
                         f"{p['refuerzo_horizontal']['texto']:>12}")
            cu = p.get("cuantia", {})
            if cu:
                L.append(_dato("ρ / ρmáx",
                               cu["rho"] / cu["rho_max"] if cu["rho_max"] else 0,
                               "—",
                               "sección suficiente (C.10.3.5)" if cu["seccion_suficiente"]
                               else "SECCIÓN INSUFICIENTE — engrosar"))
            L.append(f"  {'cortante':<34}"
                     f"{'CUMPLE' if p.get('corte_cumple') else 'NO CUMPLE':>12}"
                     f"   Vu={p.get('Vu', 0):,.2f} ≤ φVc={p.get('phiVc', 0):,.2f}")
            L.append("")

    L += _seccion("veredicto")
    for nombre, analisis in (("Estabilidad estática:", {"valido": True, **resultado}),
                             ("Estabilidad sísmica: ", sismo)):
        if analisis:
            L.append(f"  {nombre} " + (
                "SIN SOLUCIÓN" if not analisis["valido"]
                else "NO CUMPLE: " + ", ".join(analisis["no_cumple"]) if analisis["no_cumple"]
                else "SIN VEREDICTO, falta: " + ", ".join(analisis["falta"]) if analisis["falta"]
                else "CUMPLE"))
    if global_:
        L.append("  Estabilidad global:   " + ("SIN SOLUCIÓN" if not global_.get("valido")
                                               else "CUMPLE" if global_["cumple"] else "NO CUMPLE"))
    if diseno:
        L.append("  Secciones de concreto: " + (
            "SIN SOLUCIÓN" if not diseno["valido"] else "CUMPLEN"
            if diseno["corte_cumple_todo"] and diseno["secciones_suficientes"]
            else "NO CUMPLEN"))

    L += _seccion("alcance — lo que esta memoria NO cubre")
    faltantes = []
    if not sismo:
        faltantes.append("verificación sísmica (H.6.8)")
    elif hay_agua:
        faltantes.append("sismo con el agua detrás del muro: la sección 7 va sin ella")
    if not global_:
        faltantes.append("estabilidad global / falla profunda")
    if not diseno:
        faltantes.append("diseño del refuerzo")
    elif sismo and sismo["valido"] and any(
            diseno.get(k, 0.0) != sismo["sismo"][k] for k in ("kh", "kv")):
        faltantes.append("refuerzo con el sismo de la sección 7 (C.9-5 y C.9-7): el "
                         "diseño se hizo con otros kh o kv")
    if desplante["cumple"] is None:
        faltantes.append("desplante de 1 m (H.6.7(a)): falta la profundidad de la base")
    faltantes += ["asentamientos", "drenaje del trasdós",
                  "juntas de dilatación y construcción"]
    for f in faltantes:
        L.append(f"  · {f}")

    L.append("")
    L.append(_linea("═"))
    return "\n".join(L)


# ══════════════════════════════════════════════════════════════════════════════
# CABEZAL DE PILOTES
# ══════════════════════════════════════════════════════════════════════════════

def memoria_cabezal(resultado: dict, capacidad: dict | None = None,
                    traccion: dict | None = None,
                    proyecto: str = "") -> str:
    """Memoria del cabezal a partir de cabezal_pilotes.verificar_cabezal."""
    L = []
    L += _titulo("memoria de cálculo — cabezal de pilotes")
    if proyecto:
        L.append(f"  Proyecto: {proyecto}")
        L.append("")
    L.append("  Norma: NSR-10 · Títulos C (concreto) y H (geotecnia)")
    L.append("  Unidades: m, Tn, Tn/m²")

    gr = resultado["grupo"]
    L += _seccion("1. grupo de pilotes")
    L.append(_dato("configuración", f"{gr['m']} × {gr['n']}"))
    L.append(_dato("número de pilotes", gr["n_pilotes"]))
    L.append(_dato("s / D", gr["s_sobre_D"], "—",
                   "separación mínima 2.5·D"))
    L.append(_dato("separación suficiente", gr["separacion_suficiente"]))
    L.append(_dato("eficiencia η", gr["eficiencia"], "—",
                   "Converse-Labarre"))

    if capacidad:
        L += _seccion("2. capacidad de un pilote")
        fr = capacidad.get("friccion", {})
        pu = capacidad.get("punta", {})
        if "detalle" in fr:
            L.append(f"  {'estrato':<12}{'método':<14}{'fs':>10}"
                     f"{'espesor':>10}{'aporte':>12}")
            L.append("  " + "─" * (ANCHO - 4))
            for i, d in enumerate(fr["detalle"], 1):
                L.append(f"  {i:<12}{d.get('metodo', d.get('tipo', '')):<14}"
                         f"{d['fs']:>10,.3f}{d['espesor']:>10,.2f}"
                         f"{d['aporte']:>12,.3f}")
            L.append("  " + "─" * (ANCHO - 4))
        L.append(_dato("Qs fricción", fr.get("Qs", 0.0), "Tn"))
        L.append(_dato("Qp punta", pu.get("Qp", 0.0), "Tn"))
        L.append(_dato("Qu último", capacidad.get("Qu", 0.0), "Tn"))
        L.append(_dato("Q admisible", capacidad.get("Q_adm", 0.0), "Tn",
                       "FS distintos para fricción y punta"))
        if abs(capacidad.get("Q_adm", 0.0) - resultado["Q_adm_pilote"]) > 0.005:
            L.append("  ATENCIÓN: NO es la que se usó para revisar, "
                     f"{resultado['Q_adm_pilote']:,.2f} Tn.")

    rep, rep_u = resultado["reparto"], resultado["reparto_mayorado"]
    L += _seccion("3. reparto de cargas (cabezal rígido)")
    L.append("  Qi = P/n + Mx·yi/Σy² + My·xi/Σx²")
    L.append("")
    L.append(f"  {'pilote':<10}{'x [m]':>10}{'y [m]':>10}{'Q [Tn]':>14}{'Qu [Tn]':>14}")
    L.append("  " + "─" * (ANCHO - 4))
    for i, ((x, y), q, qu) in enumerate(zip(resultado["posiciones"], rep["cargas"],
                                            rep_u["cargas"]), 1):
        marca = "  ← tracción" if min(q, qu) < 0 else ""
        L.append(f"  {i:<10}{x:>10,.2f}{y:>10,.2f}{q:>14,.3f}{qu:>14,.3f}{marca}")
    L.append("  " + "─" * (ANCHO - 4))
    L.append(_dato("Q máxima", rep["Q_max"], "Tn", "servicio"))
    L.append(_dato("Q mínima", rep["Q_min"], "Tn", "servicio"))
    L.append(_dato("Qu máxima", rep_u["Q_max"], "Tn", "mayorada"))
    Pu, Mux, Muy = resultado["ultimas"]
    L.append(f"  Mayoradas: Pu = {Pu:,.2f} Tn, Mux = {Mux:,.2f} y Muy = {Muy:,.2f} Tn·m"
             + (" (1.6 × servicio)" if resultado["ultimas_supuestas"] else ""))

    cap, pil = resultado["capacidad"], resultado["pilote"]
    L += _seccion("4. verificación del pilote")
    L.append(_dato("Q adm × eficiencia", cap["Q_adm_efectiva"], "Tn",
                   f"= {resultado['Q_adm_pilote']:,.2f} × {gr['eficiencia']:,.3f}"))
    L.append(_tope("Q máx + peso del cabezal", cap["Q_max"], cap["Q_adm_efectiva"],
                   cap["cumple"], "Tn"))
    L.append(f"  Concreto del pilote, f'c = {pil['fc']:g} kg/cm² (C.15.11.3):")
    coef = pil["Q_limite"] / (pil["fc"] * pil["Ag_cm2"] / 1000.0)
    L.append(_tope(f"  servicio, {coef:.2f}·f'c·Ag", pil["Q"], pil["Q_limite"],
                   pil["Q"] <= pil["Q_limite"], "Tn"))
    L.append(_tope("  mayorada, 0.35·f'c·Ag", pil["Qu"], pil["Qu_limite"],
                   pil["Qu"] <= pil["Qu_limite"], "Tn"))

    pun, pco, alt = (resultado[k] for k in ("punzonamiento", "punzonamiento_columna", "altura"))
    L += _seccion("5. altura y punzonamiento del cabezal")
    L.append(_veredicto("altura d sobre el refuerzo", alt["d"], alt["minimo"], alt["cumple"], "m")
             + "  (C.15.7)")
    for quien, p, bo, vu in (
            ("pilote", pun, {"interior": "π(D + d)", "borde": "π(D + d)/2 + 2·borde",
                             "esquina": "π(D + d)/4 + los dos bordes",
                             "de lado a lado": "el ancho del cabezal"}.get(pun.get("lugar")),
             "Vu = Qu máxima"),
            ("columna", pco, "4(c + d)", "Vu con su momento (C.11.11.7)")):
        L += ["", f"  {quien.upper()}" + (f" ({p['lugar']})" if "lugar" in p else "")]
        if not p["aplica"]:
            L += textwrap.wrap(p["motivo"], ANCHO - 4, initial_indent="  No aplica: ",
                               subsequent_indent="  ")
            continue
        L.append(_dato("bo perímetro crítico", p["bo"], "m", f"= {bo}"))
        L.append(_dato("φVc", p["phiVc"], "Tn", f"= φ·{p['coef']:.3f}·√f'c·bo·d"))
        L.append(_tope(vu, p["Vu"], p["phiVc"], p["cumple"], "Tn"))
        L.append(_dato("aprovechamiento", p["aprovechamiento"], "—"))

    if "flexion_x" in resultado:
        L += _seccion("6. flexión y cortante del cabezal")
        for eje in ("x", "y"):
            fl = resultado[f"flexion_{eje}"]
            co = resultado[f"cortante_{eje}"]
            mo = resultado[f"momento_{eje}"]
            L.append(f"  DIRECCIÓN {eje.upper()}")
            L.append(_dato("Mu en cara de columna", mo["Mu"], "Tn·m",
                           f"{mo['n_aportan']} pilote(s) fuera de la cara"))
            alcanza = fl["cuantia"]["seccion_suficiente"]
            L.append(_dato("As requerido", fl["As_req_cm2"], "cm²",
                           "NO CUMPLE: la sección no alcanza" if not alcanza else
                           "manda el mínimo" if fl["manda_minimo"] else ""))
            an = resultado[f"anclaje_{eje}"]
            L.append(f"  {'anclaje de la parrilla (C.15.6)':<34}{an['forma']}   (hay "
                     f"{an['hay']:.0f} cm; rectas piden {an['recta']:.0f} y con gancho {an['gancho']:.0f})")
            L.append(_tope("Vu a d de la cara", co["Vu"], co["phiVc"],
                           co["Vu"] <= co["phiVc"], "Tn"))
            L.append(_tope("Vu en la cara (CR15.5.4)", co["Vu_cara"], co["phiVc_cara"],
                           co["Vu_cara"] <= co["phiVc_cara"], "Tn"))
            L.append("")

    if traccion and traccion.get("aplica"):
        L += _seccion("7. tracción — arrancamiento")
        L.append("  Al levantar, la punta NO aporta y el peso propio SÍ.")
        L.append("")
        ind, blo = traccion["individual"], traccion["bloque"]
        L.append(_dato("T máxima por pilote", traccion["T_max_pilote"], "Tn"))
        L.append(_dato("T total del grupo", traccion["T_total"], "Tn"))
        L.append(_dato("Q adm individual", ind["Q_adm_traccion"], "Tn",
                       f"= ({ind['factor']}·Qs + W)/{ind['fs']}"))
        L.append(_dato("Q adm bloque", blo["Q_adm_bloque"], "Tn"))
        L.append(f"    = (perímetro·Σ(su·ΔL) + W_suelo + W_cabezal)/{blo['fs']}")
        L.append(_dato("modo crítico", traccion["modo_critico"]))
        L.append(f"  {'tracción':<34}"
                 f"{'CUMPLE' if traccion['cumple'] else 'NO CUMPLE':>12}")

    L += _seccion("veredicto")
    L.append("  Cabezal y grupo: " + {True: "CUMPLE", False: "NO CUMPLE:", None:
             "SIN VEREDICTO, falta lo que dice el alcance"}[resultado["cumple_todo"]])
    L += [f"  · {motivo}" for motivo in resultado["no_cumple"]]
    if rep["hay_traccion"] and not traccion:
        L.append("  ATENCIÓN: hay pilotes traccionados y NO se verificó el")
        L.append("  arrancamiento. Falta ese chequeo.")

    L += _seccion("alcance — lo que esta memoria NO cubre")
    faltantes = [f"{f} (no se dio el lado de la columna)" for f in resultado["falta"]]
    if not capacidad:
        faltantes.append("capacidad geotécnica del pilote")
    if not traccion and rep["hay_traccion"]:
        faltantes.append("arrancamiento de los pilotes traccionados")
    if not resultado.get("arranques"):
        faltantes.append("paso de la carga de la columna (C.15.8): faltan sus barras")
    faltantes += ["capacidad del grupo como bloque (H.4.4.1)", "asentamiento del grupo", "carga lateral y momento en el pilote",
                  "refuerzo longitudinal del pilote", "efecto de fricción negativa",
                  "peso del suelo encima del cabezal, si no viene en P"]
    for f in faltantes:
        L.append(f"  · {f}")

    L.append("")
    L.append(_linea("═"))
    return "\n".join(L)
