# Suite Estructural NSR-10 — Seismic Design Engine

![tests](https://github.com/jfcg2407-gif/suite-estructural-nsr10/actions/workflows/tests.yml/badge.svg)

A Python engine that automates the **seismic design of reinforced-concrete
buildings** under the Colombian building code **NSR-10**, integrated with
**ETABS 22** (CSI's structural-analysis software) through its COM API.

This repository is the **public, self-contained core** of a larger desktop
application: the pure NSR-10 calculation modules and their test suite. The full
app (Streamlit UI, live ETABS COM integration, Revit/BIM export, and client
projects) is private. Everything here runs standalone with `numpy` and the
standard library — **1167 unit tests, all green**.

> Built solo as an engineering + software portfolio by a civil engineer who
> codes. Domain: earthquake-resistant design of concrete frames (NSR-10 Title A
> seismic, Title C concrete).

![Dashboard — project mission control with live 3D model and seismic base shear](docs/dashboard.png)

*Mission control: project status, live 3D model, and the seven-stage pipeline.*

![Modeling — custom CAD canvas with grid, sections, slabs and dimensions](docs/modeling-canvas.png)

*Custom CAD canvas (no external library): draw columns, beams, slabs and walls
directly, with live NSR-10 checks and a 3D view.*

---

## Why it exists

Structural design in Colombia is a repetitive loop: model the building, run the
seismic analysis, read drifts, size the columns and beams, check the code, and
iterate — by hand, across several tools. This project turns that loop into a
reproducible pipeline: one portable project file flows through seven stages, and
the sections are **found automatically** (goal-seek) to the minimum that passes
both strength and drift, verifying every step in ETABS.

## What the full application does (context)

```mermaid
flowchart LR
    A[Model<br/>custom CAD canvas] --> B[Loads & mass<br/>NSR-10 Title B]
    B --> C[Seismic<br/>ELF + spectrum A.2.6]
    C --> D[Build model<br/>ETABS 22 · COM]
    D --> E[Results<br/>drifts · P-Δ · modal]
    E --> F[Design & detailing<br/>Title C · rebar]
    F --> G[Foundations<br/>footings · piles · mats]
    G --> H[Deliverables<br/>DXF plans · PDF · BIM/Revit · budget]
```

- **ETABS COM integration** (pythonnet): builds the model, runs the analysis,
  reads results, and designs the concrete programmatically.
- **Automatic section iteration** (goal-seek): grows/shrinks columns and beams to
  the minimum section that satisfies reinforcement ratio (C.10.9.1) *and* drift
  (A.6.4), re-verifying in ETABS each round.
- **BIM export** to Revit (via Dynamo) and **IFC**, with quantity take-off
  reconciled to the kilogram against the design.
- Design modules calibrated 1:1 against professional spreadsheets: isolated /
  connected / corner footings, retaining walls, pile caps, one- and two-way
  slabs, flat plates, capacity-designed shear walls, confined masonry (Title E).

## What's in this repository (the runnable core)

| Module | What it computes | Code reference |
|--------|------------------|----------------|
| [`engine/fhe.py`](engine/fhe.py) | NSR-10 seismic spectrum + Equivalent Lateral Force (Cu·Ta period cap, base shear, storey distribution, 5 % accidental torsion, when the method is allowed) | A.2.6 / A.3.4.2 / A.3.6.7 / A.4 |
| [`engine/nsr10_data.py`](engine/nsr10_data.py) | Code tables — 32 capital cities (Aa/Av), soil factors Fa/Fv, use groups, structural systems with their zone and height limits, irregularities and design R | A.2.3 / A.2.4 / A.3.2 / A.3.3 |
| [`engine/cortante_viga.py`](engine/cortante_viga.py) | Beam shear by capacity design (probable moments, stirrups), minimum clear span and width | C.21.5.4 / C.21.5.1 / C.21.3.4.1 |
| [`engine/secciones.py`](engine/secciones.py) | Section grammar / parsing (`C75x40`, `V30x50`, `C27,5x30`, `0.30x0.50`) | — |
| [`engine/despiece.py`](engine/despiece.py) | Reinforcement detailing (bar selection, beam steel limits, column ties and minimum dimensions for DES and DMO, lap splices and where they are allowed) | C.12 / C.21.5.2 / C.21.3.4 / C.21.6 / C.21.3.5 |
| [`engine/nudos.py`](engine/nudos.py) | Beam-column joints, fed with the rows `despiece.py` returns — strong column / weak beam in both sway directions with the slab steel, joint shear with the 1.7/1.2/1.0 confinement cases, bars through or hooked into the joint, ties inside the joint, and column shear by capacity design for DES and DMO | C.21.6.2 / C.21.7 / C.21.6.5 / C.21.3.3 / C.21.3.6 / C.9.3.4 |
| [`engine/zapatas.py`](engine/zapatas.py) | Footing design — isolated, connected and corner footings under square or rectangular columns: biaxial pressure, punching with moment transfer, strap beams with the column moment and the seismic tie force, live load absent wherever that is worse, bar anchorage and column-to-footing load transfer | C.15 / C.11.11 / C.12 / A.3.6.4.2 / Title H |
| [`engine/zapata_combinada.py`](engine/zapata_combinada.py) | Combined footing — two columns on one rectangular footing, free or against the property line: live load on both, either or neither column, moments in both senses, top and bottom steel, transverse beams that carry the whole column load, punching on the controlling perimeter; keeps the one with the least concrete among those that pass everything | C.15.10 / C.11.11 / C.12 / B.2.3.1 |
| [`engine/muro_contencion.py`](engine/muro_contencion.py) | Cantilever retaining wall — Rankine earth pressure (or at rest, for walls that cannot move, H.6.4), groundwater behind the wall (H.6.5: saturated fill, water thrust, uplift), overturning, sliding with shear key, bearing, seismic check by Mononobe-Okabe, and stem / toe / heel reinforcement from the factored soil reactions of every C.9.2.1 combination, seismic included | Title H / C.9.2 / C.14 / C.15 |
| [`engine/cabezal_pilotes.py`](engine/cabezal_pilotes.py) | Piles and pile cap — α and β skin friction with the code's interface reduction (H.4.7.2), end bearing, mixed stratigraphy with water table, group efficiency, load distribution for any layout, concrete limit of the pile (C.15.11.3), punching (both modes: pile-through-cap and column-through-cap), one-way shear, flexure, and uplift; service loads for the piles and factored loads for the cap | Title H / C.15 |
| [`engine/estabilidad_global.py`](engine/estabilidad_global.py) | Global (deep-seated) slope failure — method of slices, Fellenius and simplified Bishop, critical-circle search, pseudo-static seismic; checked against Taylor (1937) and the ACADS simple slope | Title H |
| [`engine/flexion.py`](engine/flexion.py) | Single source for flexural steel, minimum steel, shear and punching capacity and material limits, shared by every module | C.7.12 / C.10 / C.11 |
| [`engine/memoria.py`](engine/memoria.py) | Calculation report in plain text for retaining walls and pile caps — inputs, the main formulas, every check against its limit, why it fails if it fails, and an explicit list of what was **not** verified | — |

All pure functions, no side effects, unit-tested. Highlights of how the maths is
verified — none of it rests on a number copied from somewhere:

- **Seismic core** follows the exact A.2.6 formulas (plateau `2.5·Aa·Fa·I`,
  descending `1.2·Av·Fv·I/T`, long `1.2·Av·Fv·TL·I/T²`).
- **Footings** reproduce the statics of a professional strap-footing spreadsheet (soil
  reaction, footing area, beam moment). Where the sheet falls short of the code — stirrups,
  punching with column moment, steel banded under the column — the module follows the code.
  Isolated, connected, corner and combined footings were then judged by a second implementation,
  written from the code text without seeing this one, on 2,562, 287, 179 and 259 random designs.
  That is how the straight-bar anchorage and two beam minimums got fixed. 1,842 columns and 937
  beams went through the same check.
- **Retaining walls** calibrated against three professional spreadsheets, each
  one re-derived outside Excel first. One of them turned out to use a `Ka` that
  does not follow Rankine from its own stated `φ` — so the module takes an
  explicit `ka` and the discrepancy is documented instead of silently absorbed.
- **Mononobe-Okabe** reduces to Rankine at `kh = 0` to machine precision
  (1e-16). That identity is a test: it needs no external reference.
- **Piles** reproduce a geotechnical spreadsheet to 6e-07 across four checks.
  A second sheet was rejected as a reference because one of its strata does not
  follow the α method it declares — fixing that would have fixed someone
  else's error.
- **Beam-column joints** were computed twice: a second implementation, written from the
  code text without seeing this one, agrees within 0.5% on 440 random joints and 880
  column shears. Every column and beam that passes on its own still has to pass here.
- **Slope stability** reproduces Taylor's stability numbers for 60°, 75° and vertical
  cuts within 0.2% and the ACADS simple slope (0.99 against a published 1.00), and is
  held by invariants: a slope and its mirror image give the same factor, Bishop always
  exceeds Fellenius, and with `φ = 0` the factor is exactly linear in cohesion.
- **Shared flexure and shear engine** — `tests/test_flexion.py` forces every
  module's wrapper to agree, so the formula cannot drift into divergent copies.
  Code constants (φ factors, minimum steel, material limits) are declared once; a
  test asserts `flexion` imports nothing from the engine, so it stays the leaf
  everything else can depend on.
- **Lap splices** follow C.12.2.2 + C.12.15.1 (Class B = 1.3·ld) computed from the
  actual f'c and bar size, not a fixed table. The fixed table this replaced was the
  simple ld at a higher f'c — 23–37% short, and lap length feeds the cut length on
  the bar schedule, so bars were being cut short on site.
- **Code coefficients are derived, not transcribed.** NSR-10 writes the shear
  expressions in MPa only; the working-unit forms are computed from them with the
  exact conversion. Writing them pre-rounded (0.53 for 0.5429, 1.06 for 1.0538)
  made the same rule give 2.4% different answers depending on which module you
  entered through.
- **Steel weights** are computed from the geometric area of the bar diameter and
  match the ASTM A615 catalogue within 0.7% across all nine bar sizes, so the
  bar schedule reconciles with the BIM model rather than approximating it.
- **Duplicated logic is the recurring bug**, so it gets its own tests. Three
  separate copies of one rule had already drifted: the section-name parser, the
  flexure formula, and `Ta = Ct·hn^α`, whose second copy matched the table key
  as a substring and silently sent every wall system to the moment-frame
  default — a 32% shortfall in base shear on a 30 m building, invisible below
  15 m because both periods land on the spectrum plateau. Each now has a test
  asserting the wrapper and the single source return the same number.

## Try it

Two worked examples run on this repository alone:

```bash
pip install numpy
python examples/portico_des.py        # three-storey frame: loads -> bars -> joints -> footing
python examples/muro_en_voladizo.py   # retaining wall: soil -> calculation report
```

The first one sizes an interior frame of a small residential building in Armenia (Aa = 0.25) for
special energy dissipation (DES). It runs its own elastic analysis, designs beams and columns, checks
every joint with the bars it just placed, and grows the columns until everything passes:

```
  C40x40: no cumplen 3: columna fuerte, interior, piso 1; columna fuerte, interior, piso 2; ...
  C45x45: no cumplen 1: barras de la viga en el nudo, interior, piso 3
  C50x50: cumple todo

Sismo   W = 7046 kN · T = 0.36 s · V = 818 kN (11.6 % del peso)

Viga piso 1   V35x50 · Mu = −171 y +85 kN·m · arriba 4Ø3/4" (#6) · abajo 3Ø5/8" (#5)
        Ø3/8" (#3): 1@5, @7.5 en 2h=100 cm, resto @20 cm, @10 en los traslapos + 1 gancho(s) ...

Columna de interior, piso 1   C50x50 · 14Ø5/8" (#5)
        Ø3/8" (#3): @5 en lo=50 cm, resto @7.5 cm + 2 gancho(s) suplem. (3×3 ramas)
        ΣMnc/ΣMnb = 1.83 · nudo Vu = 946 de 1124 kN · columna Ve = 248 kN
```

With 40 cm columns the beams are too strong for the columns; with 45 cm the beam bars are too thick
to pass through the joint (C.21.7.2.3). Neither shows up when beams and columns are designed one at
a time. It is an example, not a design: drifts, the other direction and torsion are left out.

## Run the tests

```bash
pip install numpy
python -m unittest discover -s tests -v
```

```
Ran 1167 tests ... OK
```

`tests/test_ejemplos_publicados.py` repeats designs other people already published: the beam in the
ETABS verification manual (only the rules NSR-10 shares), the base shear of a four-storey building in
Bucaramanga (DYNA, 2018), the seismic loads of fifteen shear walls by UIS (Tecnura, 2016), the base
shear of three buildings from Colombian theses and the design spectrum worked out in a video lesson.

## Tech stack (full application)

`Python` · `Streamlit` · `pandas` · `numpy` · `scipy` · `plotly` ·
`pythonnet` (ETABS COM) · `ezdxf` (DXF/DWG) · `ReportLab` (PDF) ·
`Revit` + `Dynamo` (BIM) · `PyNite` (FE cross-check) · `pytest` / `unittest`

## Standards

Everything follows **NSR-10** (Reglamento Colombiano de Construcción Sismo
Resistente), the Colombian adaptation of ACI 318 for concrete and ASCE-style
seismic provisions. Never ASCE directly — the seismic scheme, load combinations,
and detailing are all NSR-10.

## Author

Juan Felipe Cabrera Guzmán — Civil Engineer & Python developer.
Structural automation / AEC tech. Open to remote work.

## License

MIT — see [LICENSE](LICENSE).
