"""
Un muro de contención en voladizo de 4 m, del suelo a la memoria de cálculo:

    python examples/muro_en_voladizo.py

Relleno con φ = 32°, sobrecarga de 1 Tn/m², una llave de 50 cm y sismo de Medellín en suelo D.
Agranda la base de a 10 cm hasta que cumple volcamiento, deslizamiento, excentricidad y presión,
sin sismo y con sismo, y entonces arma la pantalla, la punta y el talón. Manda el
deslizamiento con sismo.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine import muro_contencion as muro  # noqa: E402
from engine.fhe import interpolar_detalle  # noqa: E402
from engine.memoria import memoria_muro  # noqa: E402
from engine.nsr10_data import CIUDADES, FA_AA, FA_TABLE  # noqa: E402

GEOMETRIA = dict(H=4.0, t_zapata=0.45, t_pantalla=0.35)                 # m
SUELO = dict(gamma_relleno=1.8, phi_grados=32.0, sigma_adm=18.0, mu_friccion=0.50)       # Tn y m
OTROS = dict(q=1.0, D_empotramiento=1.0, d_llave=0.50,                   # Tn/m², m
             phi_cimentacion=30.0, gamma_cimentacion=1.8)
FC, FY = 210.0, 4200.0                                                   # kg/cm²


def disenar():
    Aa = CIUDADES["Medellín (Antioquia)"][0]
    kh = muro.coeficiente_sismico(Aa, interpolar_detalle(FA_TABLE, FA_AA, "D", Aa)["valor"])
    for i in range(20, 61):
        base = i / 10
        geo = dict(GEOMETRIA, L_base=base, a_punta=round(base / 4, 2))
        estatico = muro.verificar(**geo, **SUELO, **OTROS)
        sismico = muro.verificar_sismo(**geo, **SUELO, **OTROS, kh=kh)
        if estatico["cumple_todo"] and sismico["cumple_todo"]:
            break
    acero = muro.disenar(estatico, geo["t_pantalla"], geo["a_punta"], geo["t_zapata"], base,
                         SUELO["gamma_relleno"], SUELO["phi_grados"], FC, FY, q=OTROS["q"], kh=kh)
    return geo, estatico, sismico, acero


def main():
    geo, estatico, sismico, acero = disenar()
    print(memoria_muro(estatico, geo, SUELO, diseno=acero, sismo=sismico, proyecto="ejemplo"))
    return geo, estatico, sismico, acero


if __name__ == "__main__":
    main()
