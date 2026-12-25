"""
engine/secciones.py — parser ÚNICO del nombre dimensional de sección.

Auditoría 2026-07-11 (A10): el nombre de sección ('C30x30', 'V25x50') es el
BUS DE DATOS del producto y ~13 módulos lo re-parseaban cada uno con su propia
regex, con gramáticas divergentes: el constructor de ETABS solo aceptaba
enteros y sobre 'C27.5x30' enganchaba «5x30» → columna de 5×30 cm en el modelo
(bug silencioso), mientras el linter y el exportador .e2k sí aceptaban
decimales. Este módulo es LA gramática; los parsers locales quedan como
wrappers finos (cada uno conserva su firma/unidades/defaults) y
tests/test_secciones.py::TestConsistenciaEntreModulos exige que coincidan —
una divergencia futura rompe la batería. En este repositorio público solo está
el wrapper de despiece.py; el resto de los consumidores vive en la app privada
y su batería corre allá.

Gramática canónica: prefijo de letras OPCIONAL + número (decimal con punto o con
coma) + 'x', 'X', '×' o '*' + número, tolerando espacios: 'C30x30', 'V25x35',
'40x60', ' c27.5 X 30 ', 'C27,5x30'. En centímetros; si los dos lados son menores de
5 están en metros ('0.30x0.50'). Nombres sin 'NxN' ('Muro20') → None (el que llama
decide su default — eso es dato del dominio de cada consumidor, no de la gramática).

Módulo PURO (sin streamlit/clr).
"""
from __future__ import annotations

import re

_NUMERO = r"(\d+(?:[.,]\d+)?)"
_PATRON = re.compile(rf"([A-Za-z]*)\s*{_NUMERO}\s*[xX×*]\s*{_NUMERO}")
LADO_MIN_CM = 5.0        # ninguna sección mide menos: por debajo, está en metros


def parse(nombre) -> tuple[str, float, float] | None:
    """'C30x30' → ('C', 30.0, 30.0) [cm]; '40x60' → ('', 40.0, 60.0);
    'C27.5x30' → ('C', 27.5, 30.0); '0.30x0.50' → ('', 30.0, 50.0). None si no hay
    patrón 'NxN'. ValueError si un lado parece en metros y el otro en centímetros."""
    m = _PATRON.search(str(nombre or ""))
    if not m:
        return None
    b, h = (float(lado.replace(",", ".")) for lado in m.groups()[1:])
    if 0 < min(b, h) and max(b, h) < LADO_MIN_CM:
        b, h = round(b * 100.0, 6), round(h * 100.0, 6)
    if min(b, h) < LADO_MIN_CM:
        raise ValueError(f"No se entiende la sección «{nombre}»: va en centímetros (C30x50) "
                         "o en metros (C0.30x0.50), los dos lados igual.")
    return m.group(1), b, h


def dims_cm(nombre, default: tuple[float, float] = (30.0, 30.0)) -> tuple[float, float]:
    """(b, h) en CENTÍMETROS. `default` si el nombre no parsea."""
    p = parse(nombre)
    return (p[1], p[2]) if p else default


def dims_m(nombre, default: tuple[float, float] = (0.30, 0.30)) -> tuple[float, float]:
    """(b, h) en METROS. `default` si el nombre no parsea."""
    p = parse(nombre)
    return (p[1] / 100.0, p[2] / 100.0) if p else default
